# The scenarios reach these by name: they look at what the libraries keep to themselves, or cause what cannot be
# caused from outside. A host app needs none of this. Everything else in the release build is removed or renamed freely.
-keepnames class org.moonpool.android.host.StorageFullException
-keep class org.moonpool.android.http.ServiceExchange { kotlin.Lazy CLIENT$delegate; }
-keepclassmembers class org.moonpool.android.host.PortalHostRuntime {
    *** *(org.moonpool.android.host.PortalHostRuntime$RetireCause, java.lang.Throwable);
}
-keep class androidx.javascriptengine.TerminationInfo { *; }
-keep class androidx.javascriptengine.MemoryLimitExceededException { <init>(java.lang.String); }
-keepclassmembers class androidx.javascriptengine.* {
    *** maybeSetIsolateDead(androidx.javascriptengine.TerminationInfo);
    *** killImmediatelyOnThread();
    *** evaluateJavaScriptAsync(java.lang.String);
}
