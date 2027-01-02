# 59. Refuse the camera, the microphone and motion on iOS

Date: 2026-12-29
Status: Accepted. The maintainer chose it on 2026-12-29. No rule of SPEC changes. It touches §9, because it is about what a mini app gets without a scope.

## Context

A web page can ask for the camera, the microphone and the motion sensors by itself, without the bridge. SPEC has no scope for them and leaves consent at
runtime open (§11). WebKit then asks the user whether the *host app* may use them, and names neither the mini app nor what was granted to it. A user who trusts the
host app says yes. For motion that was so in every host app, for the camera and the microphone in those with a usage description. T52 has shown both.

Android's WebView refuses all three unless the host's code says otherwise, and the library does not.

## Decision

- **The library answers no, for every mini app and every frame,** in `NavigationGuard`, which is the delegate that WebKit asks. The page gets `NotAllowedError`,
  `denied` or `not-allowed`.
- **There is no setting for the host.** It could only open the feature for all mini apps at once, past their grants.
- **The way back is a scope.** When SPEC has one for the camera, for example, this is the place that asks for the grant.

## Consequences

- A mini app cannot scan a code or make a call with video yet.
- Refusing later would have broken mini apps that had come to rely on it. Opening later breaks none.
- **iOS can still ask its own question once.** By WebKit's code
  ([camera and microphone](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/Cocoa/UserMediaPermissionRequestManagerProxy.mm),
  [listening](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/SpeechRecognitionPermissionManager.cpp)), it does so before WebKit asks the library, if the host app has the usage description and the user has
  never answered. The page gets nothing, whatever the user says. But a no also counts for the host app. Such a host should ask its user itself before it opens the first
  Portal, because iOS asks only once. No public setting of WebKit turns the question off. A simulator does not show it, so T60 tries it on an iPhone.
- **The location is not part of this.** Before iOS 27 a library cannot refuse it, and WebKit asks if the host app has a usage description for it.
- *Since T55:* **The screen is not part of it either.** On iOS 27.3 a page can ask for it in a host app with a usage description for the camera or the microphone, and nothing
  public refuses that ([evidence](../ios-security-verification.md#open-for-the-maintainer)).
- **Choosing a file and sharing stay as they are.** There the user picks what the page gets. A page can have such a choice open the camera at once (`capture`), and gets the
  picture that the user takes and confirms.
- A host that sets another `uiDelegate` on a Portal's WebView undoes this. The README forbids it.
