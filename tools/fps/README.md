# Sensus FPS Analyzer · CarPlay Full 0.1.12

주차 중 기록한 한 세션의 QR 사진을 읽어 네 진단 화면을 같은 시간축에 표시합니다. 사진과 결과는 PC에서만 처리합니다. 인터넷 연결이나 별도 서버가 필요하지 않습니다.

## Windows에서 사용하기

1. 차량에서 아이폰을 분리하고 **CarPlay Full → FPS test → Show QR code**를 엽니다. [측정 방법](../../README.md#한-번의-테스트로-네-화면-기록하기)을 참고하세요.
2. **Page 1 of N**부터 **Next**로 넘기며 페이지별로 한 장씩 일반 사진을 찍습니다. QR 네 모서리와 흰 여백을 모두 담고 반사와 흔들림을 피하세요. 카메라의 링크 열기 기능은 사용하지 않아도 됩니다.
3. 사진을 PC로 옮겨 `SensusFPS.exe`를 실행합니다. **QR 사진 추가**에서 같은 세션 사진을 모두 선택합니다. HEIC, HEIF, JPEG, PNG, WebP, BMP 사진과 CP12 코드가 담긴 UTF-8 텍스트 파일을 지원합니다. **Ctrl+V**로 이미지나 코드 문자열을 붙여 넣을 수도 있습니다.
4. 사진은 순서가 바뀌어도 되고 같은 사진은 한 번만 적용됩니다. 빠진 번호가 표시되면 해당 사진만 추가합니다. 다른 세션을 읽으려면 **초기화**를 누릅니다. 기존 결과 파일은 유지됩니다.
5. **분석 보고서 만들기**를 누르면 기본 브라우저에 보고서가 열립니다. **폴더 열기**로 출력 파일을 확인합니다. 기본 경로는 실행 파일 옆의 `measurements/CarPlay-XXXXXXXX/`입니다. 쓰기 권한이 없다면 **저장 위치 변경**을 사용하세요.

| 출력 | 용도 |
|---|---|
| `report.html` | 다른 파일 없이 열 수 있는 한국어 보고서. 그래프에서 같은 시점의 수치 확인, 20 FPS 미만과 30 FPS 이상 구간 비교 |
| `samples.csv` | 엑셀 등에서 열 수 있는 UTF-8 표. 각 행에 상대 종료 시각과 구간 길이, 지표, 전송 상태가 기록되고 측정 불가 값은 빈칸으로 표시 |
| `record.json` | 세션 정보와 구간별 원본 수치. 측정 불가 값은 -1로 표시 |

평균 FPS는 새 영상이 포함된 버퍼 교환 횟수를 유효 시간으로 나눕니다. P95와 P99는 새 영상 사이의 긴 간격을 확인하는 값입니다. 정지 화면에서는 새 영상 자체가 드물어질 수 있으므로 연속 스크롤 구간을 따로 보세요. 측정 당시 앱 이름이나 동작은 기록하지 않습니다. [지표 설명](../../README.md#실차에서-비교하기)을 참고하세요.

## 소스에서 실행하기

Windows 실행 파일을 이미 받았다면 아래 단계는 생략합니다. 저장소 최상위 폴더에서 Python 3.12와 Tk를 사용합니다.

```powershell
python -m pip install -r tools/fps/requirements.txt
python tools/fps/analyzer.py
```

사진 경로를 인수로 전달하면 창 없이 복원합니다. `--out`을 생략하면 현재 작업 폴더 아래 `measurements`에 저장합니다.

```powershell
python tools/fps/analyzer.py --out measurements page2.heic page1.jpg
```

[ARM 시뮬레이션](../../README.md#빌드와-테스트)을 실행한 다음 아래 명령으로 생성된 QR과 저장 파일을 대조할 수 있습니다.

```powershell
python tools/fps/test_roundtrip.py -v
```

Windows에서 실행 파일을 빌드하려면 새 가상 환경에 위 의존성을 설치한 뒤 다음을 실행합니다.

```powershell
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --onefile --windowed --noupx --workpath build/pyinstaller --distpath build/pc --specpath build/spec --name SensusFPS --collect-all pillow_heif --exclude-module numpy --exclude-module matplotlib --exclude-module scipy tools/fps/analyzer.py
```

## QR 형식

첫 부분은 `CP12:XXXXXXXX:01:02:` 형식입니다. 순서대로 형식, 전체 데이터의 CRC32, 페이지 번호, 전체 페이지 수입니다. 뒤에는 370바이트 이하의 데이터를 패딩 없는 Base32로 인코딩합니다. 전체 데이터를 재조립한 뒤 검사값을 확인합니다. 검사값은 코드의 출처를 인증하지 않습니다.

바이너리 헤더는 리틀 엔디언 `<4s4BIhhI`입니다. 각 구간은 32비트 변경 마스크와 부호 있는 차이 값의 ZigZag 및 LEB128 인코딩으로 이어집니다. 필드 순서와 범위는 [record.py](record.py), 기록 코드는 [fps_test.c](../../carplay-core/core/fps_test.c)에서 확인할 수 있습니다.
