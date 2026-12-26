# Lawora — Frontend (Flutter)

Flutter application foundation using **Riverpod**, **GoRouter**, **Dio**, and **Material 3**.

## Structure

```text
frontend/
├── config/
│   └── dev.env.example                     # Compile-time env template (--dart-define-from-file)
├── lib/
│   ├── main.dart                           # Entry point wrapping app in ProviderScope
│   ├── app/
│   │   ├── app.dart                        # MaterialApp.router root widget
│   │   ├── router/
│   │   │   ├── app_routes.dart             # Route path constants
│   │   │   └── app_router.dart             # GoRouter configuration & fallback page
│   │   └── theme/
│   │       └── app_theme.dart              # Material 3 light & dark themes
│   ├── core/
│   │   ├── config/
│   │   │   ├── env_config.dart             # String/bool.fromEnvironment bindings
│   │   │   └── app_config.dart             # Resolved immutable runtime config
│   │   ├── constants/
│   │   │   └── api_endpoints.dart          # Endpoint path builders
│   │   ├── errors/
│   │   │   └── api_exception.dart          # Structured error mapping from Dio
│   │   ├── network/
│   │   │   ├── api_client.dart             # Centralized Dio client & timeouts
│   │   │   └── logging_interceptor.dart    # Redacting dev-only HTTP logger
│   │   └── utils/
│   │       └── date_time_utils.dart        # Lightweight timestamp formatter
│   ├── shared/
│   │   ├── providers/
│   │   │   └── core_providers.dart         # appConfigProvider & apiClientProvider
│   │   └── widgets/
│   │       └── status_badge.dart           # Reusable Material 3 status pill
│   └── features/
│       ├── home/
│       │   └── presentation/
│       │       └── home_screen.dart        # Phase 1 placeholder shell screen
│       └── system_status/
│           ├── data/
│           │   ├── models/
│           │   │   └── health_status.dart  # Response models for /, /health, /health/database
│           │   └── system_status_repository.dart
│           └── presentation/
│               ├── providers/
│               │   └── system_status_provider.dart
│               └── system_status_screen.dart
└── test/
    ├── health_status_test.dart
    └── widget_test.dart
```

## Setup

```powershell
cd frontend
flutter pub get
Copy-Item config\dev.env.example config\dev.env
```

Environment variables are supplied at compile time using Flutter's built-in `--dart-define` / `--dart-define-from-file` flags (no `flutter_dotenv` asset bundling).

> **Security:** Never put `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, or `GEMINI_API_KEY` into `config/dev.env` or Dart source files.

## Running the App

### Web (Chrome / Edge)
```powershell
flutter run -d chrome --dart-define-from-file=config/dev.env
```
When `API_BASE_URL` is blank, Web automatically targets `http://127.0.0.1:8000`.

### Android Emulator
```powershell
flutter run --dart-define-from-file=config/dev.env
```
When `API_BASE_URL` is blank, Android automatically targets `http://10.0.2.2:8000`, which maps to `localhost:8000` on the host machine.

### Physical Android Phone (Same Wi-Fi)
1. Start FastAPI bound to all interfaces:
   ```powershell
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
2. Find your PC's Wi-Fi IPv4 address on Windows:
   ```powershell
   ipconfig
   ```
   Look for **IPv4 Address** under your Wi-Fi adapter (for example `192.168.1.100`).
3. Ensure Windows Defender Firewall allows inbound TCP traffic on port `8000` on your **Private** network profile.
4. Set `API_BASE_URL=http://192.168.1.100:8000` in `config/dev.env` **or** override inline:
   ```powershell
   flutter run --dart-define=API_BASE_URL=http://192.168.1.100:8000
   ```

> **Cleartext HTTP:** `android/app/src/debug/AndroidManifest.xml` enables `android:usesCleartextTraffic="true"` **only for debug builds** so local HTTP dev servers work on Android 9+. Release builds enforce HTTPS by default.

## Verification Commands

```powershell
flutter analyze
flutter test
flutter build web
flutter build apk --debug
```

## Troubleshooting

- **Connection refused on Android emulator:** Confirm FastAPI is running on port `8000` and `API_BASE_URL` is either blank (auto `10.0.2.2:8000`) or `http://10.0.2.2:8000`. Never use `127.0.0.1` inside the emulator to reach your PC.
- **Connection timed out on physical phone:** Confirm both PC and phone share the same Wi-Fi network (guest networks often isolate clients), FastAPI started with `--host 0.0.0.0`, and Windows Firewall allows inbound port `8000`.
- **CORS error on Flutter Web:** Confirm FastAPI is running with `APP_ENV=development` (which enables `CORS_ALLOW_ORIGIN_REGEX` for random `localhost` ports) or add the exact Web origin to `CORS_ALLOW_ORIGINS`.
- **`HTTP 503` on Database Connectivity card:** This is expected and honest when `DATABASE_URL` is not configured in `backend/.env` or the database host is unreachable.
