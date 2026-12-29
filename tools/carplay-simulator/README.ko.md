# Mac에서 실제 iPhone의 CarPlay 지도 드래그 시험 · 0.1.30

Mac에 연결한 iPhone의 지도를 **Apple CarPlay Simulator**에서 한 번 오른쪽으로 밉니다. 기본값은 **미리보기**입니다. 시뮬레이터에서 직접 드래그할 때와 자동 드래그할 때의 지도 반응을 비교하세요. Volvo 수신기와 차량 앱은 이 경로를 거치지 않으므로 차량의 입력 전달, FPS, QR 기록을 검증할 수 없습니다.

## 준비

1. Mac에 Xcode 또는 Command Line Tools가 필요합니다. 터미널에서 `xcrun --find clang`으로 확인하고, 없으면 `xcode-select --install`로 설치하세요. 별도 패키지나 관리자 권한으로 이 도구를 실행할 필요는 없습니다.
2. [Apple 다운로드](https://developer.apple.com/download/all/?q=Additional%20Tools)에서 **Additional Tools for Xcode**를 받아 **Hardware → CarPlay Simulator.app**을 실행하세요. iPhone을 USB 데이터 케이블로 Mac에 연결하고 연결 요청을 확인합니다. 도구는 독립 실행형 앱만 인식합니다. Device Hub에 내장된 창과 iOS Simulator는 지원하지 않습니다. [Apple의 실행 안내](https://developer.apple.com/documentation/carplay/testing-your-app-in-carplay-simulator)와 [CarPlay 개발자 가이드](https://developer.apple.com/download/files/CarPlay-Developer-Guide.pdf)를 참고하세요.
3. 터치 입력을 사용할 수 있는 구성을 고르고 지도를 엽니다. 지도 가운데에 버튼, 안내창, 핀 등이 없는지 확인하세요. 마우스로 한 번 직접 드래그해 지도 이동이 되는지 먼저 확인합니다. [Apple의 터치 입력 시연](https://developer.apple.com/videos/play/wwdc2022/10016/?time=827)도 볼 수 있습니다.

## 미리보기와 실행

1. 이 폴더를 통째로 Mac에 복사하고 **CarPlayDrag.command**를 더블클릭합니다. 파일의 실행 권한이 사라졌다면 터미널에서 이 폴더를 연 뒤 `bash CarPlayDrag.command`를 실행하세요.
2. 처음에는 **Return**만 누릅니다. macOS에서 요청하면 **시스템 설정 → 개인정보 보호 및 보안 → 손쉬운 사용**에서 실행한 터미널의 권한을 검토하세요. 허용한 뒤 터미널을 완전히 종료하고 다시 실행해야 할 수 있습니다. 권한을 허용할 수 없다면 오프라인 검사만 사용하세요. 시험이 끝나면 필요 없는 권한을 해제할 수 있습니다.
3. 시험할 시뮬레이터 창의 **제목 막대**를 클릭해 맨 앞으로 가져옵니다. 창을 한 모니터 안에 온전히 보이게 두세요. 아래 두 지점에서는 클릭하지 않고 포인터를 놓은 채 **⌥ Option**을 약 0.3초 눌렀다 뗍니다. 각 단계 제한은 45초입니다.
   - 첫 번째는 **CarPlay 영상 왼쪽 위 모서리 바로 안쪽**입니다.
   - 두 번째는 **같은 영상 오른쪽 아래 모서리 바로 안쪽**입니다. 영상에 포함된 CarPlay 도크는 포함하고, Mac의 제목 막대, 검은 여백, 시뮬레이터의 외부 조작 버튼은 제외하세요.
4. 청록색 테두리와 중앙의 화살표가 3초간 보입니다. 경로가 지도 위에 놓이는지 확인합니다. 잘못 골랐다면 처음부터 다시 선택하세요. 미리보기는 포인터 이벤트를 보내지 않습니다.
5. 실제로 실행하려면 다시 열고 **`DRAG`**를 입력한 뒤 Return을 누릅니다. 3번처럼 두 모서리를 지정하고, 미리보기에서 경로를 확인한 뒤 **⌥ Option을 한 번 더** 눌렀다 뗍니다. **3초 후 한 번** 실행합니다. 완료할 때까지 창과 포인터를 그대로 두고 지도 반응을 확인하세요.

**취소하려면 ⇧ Shift를 누르고 계세요.** 창이 바뀌거나 이동·변경된 경우, 경로가 다른 창 또는 인식 가능한 UI 버튼에 가려진 경우, 마우스 버튼이나 보조 키가 눌린 경우에도 중단합니다. 누름 이후 중단하면 마지막 요청 지점에서 원래 프로세스에만 해제를 한 번 시도합니다. 앱 종료, 권한 철회, 강제 종료 시 해제 전달은 보장되지 않습니다.

## 결과 해석

| 항목 | 기준 |
|---|---|
| 가상 영상 | 748 × 856 px. 선택한 영상의 너비와 높이에 각각 비례해 macOS 화면 좌표로 변환 |
| 누름 | 0 ms에 (254, 428) |
| 이동 | 50~1,000 ms에 12 px씩 20회, 총 240 px 오른쪽으로 이동 |
| 해제 | 1,050 ms에 (494, 428) |
| 지연 | 직전 요청 후 최소 50 ms를 기다리고 창을 재확인. 150 ms를 초과하면 중단 |

예를 들어 선택한 영상의 너비가 374 pt이면 이동 거리는 120 pt입니다. 화면 비율이 다를 때는 상대 위치와 동작만 비교하세요. CP29 B와 거리 및 횟수, 목표 간격이 같습니다. CP29 B의 시작 위치는 차량 앱 내부 슬라이더를 기준으로 하며 여기서는 경로를 영상 중앙에 배치했습니다.

터미널의 **요청 ms**는 Mac에서 각 이벤트 전송을 요청한 시각입니다. 22건이 표시돼도 시뮬레이터나 iPhone의 수신 횟수, 지도 이동량을 뜻하지 않습니다. 화면이 움직이지 않으면 직접 드래그와 자동 드래그의 결과를 각각 남겨 주세요. 이 도구는 화면을 녹화하거나 네트워크로 데이터를 보내지 않습니다.

## 동작 범위와 문제 해결

- 첫 지점에서 중단되면 Apple 서명과 `com.apple.CarPlaySimulator` 식별자, `CarPlay Simulator`로 시작하는 표준 창 제목, 손쉬운 사용 권한을 확인하세요. 이 조건에 맞지 않거나 접근성 정보를 제공하지 않는 버전은 실행되지 않습니다.
- 두 모서리 사이는 최소 240 × 180 pt여야 합니다. 선택 중 다른 창을 클릭하지 마세요. 창 크기, 위치, 제목이 바뀌면 다시 지정해야 합니다.
- 각 요청 직전에 맨 앞 앱, 선택한 창과 위치, 해당 지점의 접근성 요소를 검사합니다. 화면 안에서 바뀌는 iPhone 콘텐츠나 팝업의 의미는 판별할 수 없습니다. [Quartz 이벤트](https://developer.apple.com/documentation/coregraphics/quartz-event-services)는 세션의 일반 포인터 경로를 사용하므로 검사와 실제 배달 사이에 창이 바뀌는 상황까지 막을 수 없습니다. 다른 작업과 동시에 실행하지 마세요.
- 구현은 Apple의 [코드 서명 요구 사항](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements), [접근성 위치 확인](https://developer.apple.com/documentation/applicationservices/1462077-axuielementcopyelementatposition), [이벤트 소스 상태](https://developer.apple.com/documentation/coregraphics/cgeventsourcestateid), [원래 프로세스로의 해제 요청](https://developer.apple.com/documentation/coregraphics/cgevent/posttopid(_:))을 사용합니다.

## 입력 없이 검사하기

이 폴더에서 다음 명령을 실행하세요.

```bash
bash CarPlayDrag.command --test
```

C11 컴파일러가 있는 환경에서는 좌표 변환, 미리보기의 전송 0회, 이벤트 22건의 순서·시각, 43개 위치의 중단 처리, 지연 시 해제를 검사합니다. Mac에서는 이어서 macOS 도구까지 컴파일합니다. 이 검사는 창을 열거나 접근성 권한을 요청하지 않으며 실제 iPhone의 반응은 검사하지 않습니다.
