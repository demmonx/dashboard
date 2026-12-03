# USB dashboard, Android client

A native app that shows the web interface served by the PC's dashboard service
(`python -m dashboard.api.metrics_api`, port 9000 by default) on the local network.
The screens, the pairing and the settings are the web interface's own: nothing is duplicated here.
The app only adds a connection screen, a network scan, a status message and an icon.

## Use

1. Start the service on the PC with `--lan` (see the root README, "The local network").
2. Open the app. Either:
   - type the PC's IP address (for example `192.168.1.20`) and the port (`9000` by default), then
     tap **Connect**; or
   - tap **Scan the network**: the app asks every address of the tablet's /24 subnet on that port
     and lists the dashboards that answer, by PC name. Tap one to connect.
3. The app checks the service for five seconds. If it answers, the page loads; otherwise the
   app explains what to check (service running, same Wi-Fi, PC address unchanged).
4. Pair the device as the web page asks: the code is shown on the PC.
5. The session cookie is kept by the app. Use **Change address** in the menu to switch PC.

The screen stays on while the app is open, so a tablet left on as a display does not lock.

## Build

Open the `android/` folder in Android Studio (Hedgehog or newer, JDK 17), let it sync, then
Run. From a terminal, with JDK 17 or newer (the Gradle wrapper is included):

```
gradlew :app:testDebugUnitTest
gradlew :app:assembleDebug
```

On Linux or macOS, use `./gradlew` instead. The APK is then in
`app/build/outputs/apk/debug/app-debug.apk`.

Unit tests cover the address rules, the subnet and the health-answer parsing of the scan. They
run on the JVM, without a device.

## Limits

- The PC and the device must be on the same local network. The scan only covers the /24 subnet
  of the device, so a PC on another subnet has to be entered by its address.
- The PC's address must not change: fix it in the router's DHCP settings, or enter it again.
- The traffic is plain HTTP inside the local network (see `network_security_config.xml`).
- The only setting is the PC's address and port, saved on the device.
