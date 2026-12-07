package org.moonpool.httpbroker;

import android.app.Activity;
import android.os.Bundle;
import androidx.javascriptengine.JavaScriptIsolate;
import androidx.javascriptengine.JavaScriptSandbox;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Authenticator;
import java.net.CookieHandler;
import java.net.HttpURLConnection;
import java.net.PasswordAuthentication;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import org.json.JSONArray;
import org.json.JSONObject;
import org.moonpool.cookieprofile.CorpusReplay;
import org.moonpool.cookieprofile.PublicSuffixList;

/** Runs the shared scenarios against the research broker. All cookies and credentials are public fixture values. */
public final class ProbeActivity extends Activity {
 private static final int BARRIER_SECONDS=20;
 private String run;
 private int port,second,control;
 private JSONObject report;
 private PublicSuffixList publicSuffixes;
 private final JSONArray observations=new JSONArray(),errors=new JSONArray();
 private final OkHttpClient harness=new OkHttpClient();
 private final OkHttpClient brokerClient=Broker.newClient();
 private final List<String> hostPuts=new ArrayList<>();

 static JSONObject obj(Object... fields){return Broker.obj(fields);}
 static String read(InputStream input) throws Exception {
  return input==null?"":new String(readBytes(input),StandardCharsets.UTF_8);
 }
 static byte[] readBytes(InputStream input) throws Exception {
  try(input;ByteArrayOutputStream out=new ByteArrayOutputStream()){
   byte[] bytes=new byte[4096];int n;while((n=input.read(bytes))!=-1)out.write(bytes,0,n);return out.toByteArray();
  }
 }
 static String sha256(byte[] bytes) throws Exception {
  StringBuilder digest=new StringBuilder();
  for(byte octet:MessageDigest.getInstance("SHA-256").digest(bytes))digest.append(String.format(java.util.Locale.ROOT,"%02x",octet));
  return digest.toString();
 }
 /** Stands for a host that set process-wide state for its own login. */
 final class HostHandler extends CookieHandler {
  @Override public Map<String,List<String>> get(URI uri,Map<String,List<String>> headers){return Map.of("Cookie",List.of("host_ambient=sentinel"));}
  @Override public void put(URI uri,Map<String,List<String>> headers){
   for(Map.Entry<String,List<String>> entry:headers.entrySet())if("Set-Cookie".equalsIgnoreCase(entry.getKey()))synchronized(hostPuts){hostPuts.addAll(entry.getValue());}
  }
 }
 static final class HostAuthenticator extends Authenticator {
  @Override protected PasswordAuthentication getPasswordAuthentication(){return new PasswordAuthentication("moonpool-fixture-user","not-a-secret".toCharArray());}
 }
 @Override public void onCreate(Bundle state){
  super.onCreate(state);
  run=getIntent().getStringExtra("run");port=getIntent().getIntExtra("port",0);second=getIntent().getIntExtra("second",0);control=getIntent().getIntExtra("control",0);
  report=obj("platform","android","run",run,"release",android.os.Build.VERSION.RELEASE,"sdkInt",android.os.Build.VERSION.SDK_INT,
      "processId",android.os.Process.myPid(),"observations",observations,"errors",errors,"complete",false);
  new Thread(this::execute).start();
 }
 void execute(){
  try{
   report.put("client","OkHttp "+okhttp3.OkHttp.VERSION);
   byte[] psl=readBytes(getAssets().open("public_suffix_list.dat"));
   publicSuffixes=PublicSuffixList.parse(psl);
   report.put("pslSha256",sha256(psl));
   report.put("profileObservations",CorpusReplay.run(publicSuffixes,new JSONArray(read(getAssets().open("profile-inputs.json")))));
   JSONArray cases;
   try(InputStream input=getAssets().open("cases.json")){cases=new JSONArray(read(input));}
   for(int i=0;i<cases.length();i++){
    try{observations.put(perform(cases.getJSONObject(i)));}finally{CookieHandler.setDefault(null);Authenticator.setDefault(null);}
    save("progress.json");
   }
   report.put("complete",true);
  }catch(Exception e){errors.put(obj("error",e.toString()));}
  save("report.json");
 }
 int listenerPort(String name){return name.equals("service2")?second:port;}
 String url(JSONObject c,String label,JSONObject target){
  JSONObject t=target==null?new JSONObject():target;
  String userinfo=t.optString("userinfo");
  String fragment=t.optString("fragment");
  return t.optString("scheme","https")+"://"+(userinfo.isEmpty()?"":userinfo+"@")+t.optString("host","localhost")+(t.optBoolean("defaultPort")?"":":"+listenerPort(t.optString("listener","service")))
   +t.optString("path","/s")+"?run="+run+"&case="+c.optString("id")+"&step="+label+(fragment.isEmpty()?"":"#"+fragment);
 }
 boolean held(JSONObject c,String label,String path) throws Exception {
  Request request=new Request.Builder().url("https://localhost:"+control+path+"?run="+run+"&case="+c.getString("id")+"&step="+label).build();
  try(Response response=harness.newCall(request).execute()){return new JSONObject(response.body().string()).optBoolean("held");}
 }
 JSONObject perform(JSONObject c) throws Exception {
  if(!c.optBoolean("migrationClient"))return perform(c,null);
  byte[] source=readBytes(getAssets().open("migration.js"));
  report.put("migrationSha256",sha256(source));
  try(MigrationProbe migration=new MigrationProbe(this,new String(source,StandardCharsets.UTF_8))){
   JSONObject routes=new JSONObject();
   for(String label:List.of("login","profile","missing","moved","afterReset"))routes.put(label,url(c,label,null));
   migration.start(routes);
   return perform(c,migration);
  }
 }
 private JSONObject perform(JSONObject c,MigrationProbe migration) throws Exception {
  JSONArray steps=new JSONArray(),timedOut=new JSONArray();
  Set<Broker.ServiceOrigin> registrations=new HashSet<>();
  JSONArray declared=c.optJSONArray("approved");
  if(declared==null)registrations.add(new Broker.ServiceOrigin("localhost",port));
  else for(int i=0;i<declared.length();i++){
   JSONObject entry=declared.getJSONObject(i);
   int servicePort=entry.has("port")?entry.getInt("port"):listenerPort(entry.getString("listener"));
   registrations.add(new Broker.ServiceOrigin(entry.getString("host"),servicePort));
  }
  AtomicLong clock=c.has("clock")?new AtomicLong(c.getLong("clock")):null;
  JSONArray resetFailures=c.optJSONArray("resetFailsFor");
  Broker broker=new Broker(brokerClient,registrations,publicSuffixes,
      clock==null?()->Instant.now().getEpochSecond():clock::get,
      resetFailures==null?Set.of():strings(resetFailures));
  JSONObject portals=c.getJSONObject("portals");
  for(java.util.Iterator<String> keys=portals.keys();keys.hasNext();){String id=keys.next();JSONObject p=portals.getJSONObject(id);broker.bind(id,p.getString("app"),strings(p.getJSONArray("grants")));}
  synchronized(hostPuts){hostPuts.clear();}
  Map<String,Broker.Pending> pending=new HashMap<>();
  JSONArray list=c.getJSONArray("steps");
  for(int i=0;i<list.length();i++){
   JSONObject s=list.getJSONObject(i);
   if(clock!=null&&s.has("at"))clock.set(c.getLong("clock")+s.getLong("at"));
   String op=s.getString("op"),label=s.getString("label");
   switch(op){
    case "request":{
     JSONObject given=s.optJSONObject("params");
     JSONObject params=given==null?new JSONObject():new JSONObject(given.toString());
     JSONObject target=(JSONObject)params.remove("target");
     boolean deferred=params.optBoolean("deferred");
     params.remove("deferred");
     if(!s.optBoolean("omitUrl")&&!params.has("url"))params.put("url",url(c,label,target));
     if(migration!=null){
      if(deferred||!s.optBoolean("wait",true))throw new IllegalStateException("Migration steps must wait for settlement");
      migration.expectCall("http.request",params);
     }
     Broker.Pending request=broker.request(s.getString("portal"),label,params,deferred);
     pending.put(label,request);
     if(s.optBoolean("wait",true))settle(steps,timedOut,pending,label);
     if(migration!=null)migration.reply(Objects.requireNonNull(request.outcome));
     break;
    }
    case "await":settle(steps,timedOut,pending,label);break;
    case "held":
     if(!until(()->held(c,label,"/held")))timedOut.put("held:"+label);
     break;
    case "release":held(c,label,"/release");break;
    case "awaitEvent":{
     String kind=s.getString("kind");
     if(!until(()->broker.hasEvent(kind,label)))timedOut.put("event:"+kind+":"+label);
     break;
    }
    case "startQueued":{Broker.Pending queued=pending.get(label);queued.start.run();break;}
    case "retire":broker.retire(s.getString("portal"));steps.put(obj("label",label,"op",op,"outcome",obj("ok",true)));break;
    case "bind":broker.bind(s.getString("portal"),s.getString("app"),strings(s.getJSONArray("grants")));steps.put(obj("label",label,"op",op,"outcome",obj("ok",true)));break;
    case "reset":{
     if(migration!=null)migration.expectCall("http.resetSession",new JSONObject());
     JSONObject outcome=broker.reset(s.optString("portal","A1"));
     steps.put(obj("label",label,"op",op,"outcome",outcome));
     if(migration!=null)migration.reply(outcome);
     break;
    }
    case "cookiesGet":{
     JSONObject target=s.optJSONObject("target");
     if(target==null&&s.has("path"))target=obj("path",s.getString("path"));
     steps.put(obj("label",label,"op",op,"outcome",broker.cookiesGet(s.optString("portal","A1"),url(c,label,target))));
     break;
    }
    case "cookiesSet":steps.put(obj("label",label,"op",op,"outcome",broker.cookiesSet(s.optString("portal","A1"),url(c,label,s.optJSONObject("target")),s.getJSONObject("cookie"))));break;
    case "cookiesDelete":steps.put(obj("label",label,"op",op,"outcome",broker.cookiesDelete(s.optString("portal","A1"),url(c,label,null),s.getJSONObject("cookie"))));break;
    case "snapshot":{
     String app=s.getString("app");
     JSONObject snapshot=obj("label",label,"op",op,"outcome",obj("ok",true),"jar",broker.snapshot(app));
     if(s.optBoolean("observeExpiry"))snapshot.put("persistent",broker.persistentNames(app));
     steps.put(snapshot);
     break;
    }
    case "tlsNegative":steps.put(obj("label",label,"op",op,"outcome",tlsNegative(c,label)));break;
    case "hostSeed":
     CookieHandler.setDefault(new HostHandler());Authenticator.setDefault(new HostAuthenticator());
     steps.put(obj("label",label,"op",op,"outcome",obj("ok",true)));
     break;
    case "hostRequest":steps.put(obj("label",label,"op",op,"outcome",hostRequest(c,label)));break;
    case "hostInspect":{
     boolean saw=false;
     synchronized(hostPuts){for(String value:hostPuts)saw|=value.contains(s.getString("marker"));}
     steps.put(obj("label",label,"op",op,"outcome",obj("hostSawMarker",saw)));
     break;
    }
    case "hostClear":
     CookieHandler.setDefault(null);Authenticator.setDefault(null);
     steps.put(obj("label",label,"op",op,"outcome",obj("ok",true)));
     break;
    default:throw new IllegalArgumentException(op);
   }
  }
  JSONObject observation=obj("case",c.getString("id"),"steps",steps,"events",broker.events,"timedOut",timedOut);
  if(migration!=null)observation.put("migration",obj("engine","JavaScriptSandbox","result",migration.finish()));
  return observation;
 }

 /** Test driver for one fixed scenario. Requests use the native scenario's bound Portal and parameters. */
 private static final class MigrationProbe implements AutoCloseable {
  private final JavaScriptSandbox sandbox;
  private JavaScriptIsolate isolate;

  MigrationProbe(Activity activity,String source) throws Exception {
   if(!JavaScriptSandbox.isSupported())throw new IllegalStateException("Migration JavaScriptSandbox unsupported");
   sandbox=JavaScriptSandbox.createConnectedInstanceAsync(activity).get(BARRIER_SECONDS,TimeUnit.SECONDS);
   try{
    isolate=sandbox.createIsolate();
    evaluateOk(source);
   }catch(Exception failure){close();throw failure;}
  }

  private String evaluate(String script) throws Exception {
   return isolate.evaluateJavaScriptAsync(script).get(BARRIER_SECONDS,TimeUnit.SECONDS);
  }

  private void evaluateOk(String script) throws Exception {
   if(!"ok".equals(evaluate(script)))throw new IllegalStateException("Migration script did not acknowledge the call");
  }

  void start(JSONObject routes) throws Exception {
   evaluateOk("migrationProbe.start("+JSONObject.quote(routes.toString())+")");
  }

  private JSONObject waitFor(String method) throws Exception {
   long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(BARRIER_SECONDS);
   while(System.nanoTime()<deadline){
    String result=evaluate("migrationProbe."+method+"()");
    if(!"null".equals(result))return new JSONObject(result);
    Thread.sleep(25);
   }
   throw new IllegalStateException("Migration script did not produce the expected observation");
  }

  void expectCall(String method,JSONObject parameters) throws Exception {
   JSONObject call=waitFor("take");
   JSONObject actual=call.getJSONObject("parameters");
   if(call.length()!=2||!method.equals(call.opt("method"))||actual.length()!=parameters.length()){
    throw new IllegalStateException("Migration call differs from the fixture step");
   }
   for(java.util.Iterator<String> keys=parameters.keys();keys.hasNext();){
    String key=keys.next();
    if(!Objects.equals(parameters.get(key),actual.opt(key)))throw new IllegalStateException("Migration parameters differ from the fixture step");
   }
  }

  void reply(JSONObject outcome) throws Exception {
   evaluateOk("migrationProbe.reply("+JSONObject.quote(outcome.toString())+")");
  }

  JSONObject finish() throws Exception {
   JSONObject result=waitFor("report");
   if(!"null".equals(evaluate("migrationProbe.take()")))throw new IllegalStateException("Migration script left a pending call");
   return result;
  }

  @Override public void close(){
   if(isolate!=null)isolate.close();
   sandbox.close();
  }
 }
 static Set<String> strings(JSONArray values) throws Exception {
  Set<String> found=new HashSet<>();
  for(int i=0;i<values.length();i++)found.add(values.getString(i));
  return found;
 }
 interface Check {boolean ok() throws Exception;}
 static boolean until(Check check) throws Exception {
  long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(BARRIER_SECONDS);
  while(System.nanoTime()<deadline){if(check.ok())return true;Thread.sleep(50);}
  return false;
 }
 void settle(JSONArray steps,JSONArray timedOut,Map<String,Broker.Pending> pending,String label) throws Exception {
  Broker.Pending found=pending.get(label);
  if(!found.done.await(BARRIER_SECONDS+10,TimeUnit.SECONDS)){timedOut.put("await:"+label);return;}
  steps.put(obj("label",label,"op","request","outcome",found.outcome));
 }
 /** The emulator's name for the host is outside the probe CA's scope, so ordinary validation must refuse it. */
 JSONObject tlsNegative(JSONObject c,String label) throws Exception {
  Request request=new Request.Builder().url(url(c,label,obj("host","10.0.2.2"))).build();
  try(Response response=harness.newCall(request).execute()){return obj("ok",true,"status",response.code());}
  catch(javax.net.ssl.SSLException e){return obj("ok",false,"code","tlsRefused","detail",e.getClass().getSimpleName());}
  catch(java.io.IOException e){return obj("ok",false,"code","notTls","detail",e.getClass().getSimpleName());}
 }
 /** The host's own HttpURLConnection: the positive control that its global state is live in this process. */
 JSONObject hostRequest(JSONObject c,String label) throws Exception {
  HttpURLConnection conn=(HttpURLConnection)new URL(url(c,label,null)).openConnection();
  conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(10000);conn.setReadTimeout(20000);conn.setUseCaches(false);
  try{
   int status=conn.getResponseCode();
   read(status>=400?conn.getErrorStream():conn.getInputStream());
   return obj("ok",true,"status",status);
  }finally{conn.disconnect();}
 }
 void save(String name){try(OutputStream out=openFileOutput(name,MODE_PRIVATE)){out.write(report.toString(2).getBytes(StandardCharsets.UTF_8));}catch(Exception ignored){}}
}
