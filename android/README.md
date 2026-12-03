# USB dashboard, Android client

A WebView that shows the web interface served by the PC's dashboard service
(`python -m dashboard.api.metrics_api`, port 9000 by default) on the local network.
The screens, the pairing and the settings are the web interface's own: nothing is duplicated here.

## Use

1. Start the service on the PC and note its address, for example `http://192.168.1.20:9000`.
2. Open the app and type the PC's IP address (for example `192.168.1.20`) and the port (`9000` by default).
   The screen stays on while the app is open.
3. Pair the phone as the web page asks: the code is shown on the PC.
4. The session cookie is kept by the app; use "Change PC address" in the menu to switch PC.

## Build

Open the `android/` folder in Android Studio (Hedgehog or newer, JDK 17), let it sync, then
Run. From a terminal, with Gradle installed:

```
gradle wrapper
gradlew :app:testDebugUnitTest
gradlew :app:assembleDebug
```

The APK is then in `app/build/outputs/apk/debug/`.

## Limits

- The PC and the phone must be on the same local network, and the PC's address must not change
  (fix it in the router's DHCP settings).
- The traffic is plain HTTP inside the local network (see `network_security_config.xml`).
