# Figrism 설치

Figrism은 명령어 도구 `figrism`이 들어 있는 파이썬 패키지입니다. 대부분은 그림 작업에 쓰는 환경에 **릴리스**를
설치하고, 그림은 따로 만든 *프로젝트 저장소*(`figrism init`으로 생성)에 둡니다. Figrism 자체를 고치는 사람만
소스 사본이 필요합니다(마지막 절).

릴리스는 [PyPI](https://pypi.org/project/figrism/)에 있어서 `pip install figrism`으로 가장 최근 릴리스를 설치합니다.

## 준비할 것

| | |
|---|---|
| 파이썬 | 3.10 이상 (테스트는 3.12에서 돌아갑니다), Windows, macOS, Linux |
| 환경 | conda(Miniconda, Anaconda) 또는 파이썬의 `venv`. 연구 프로젝트마다 환경을 하나씩 두면 재현하기 가장 쉽습니다 |
| Git | 릴리스를 설치할 때는 필요 없습니다. GitHub에서 설치하거나 Figrism 자체를 고칠 때만 필요합니다 |
| 글꼴 | 저널 프리셋은 Arial을 씁니다. Windows와 macOS에는 있고, Linux에서는 설치하세요(예: `ttf-mscorefonts-installer`). 없으면 검사가 대체된 글꼴을 보고합니다 |

## 릴리스 설치

conda를 쓸 때:

```bash
conda create -n figures python=3.12
conda activate figures
pip install figrism
```

`venv`를 쓸 때:

```bash
python -m venv .venv
.venv\Scripts\activate                 # Windows (PowerShell 또는 cmd)
source .venv/bin/activate              # macOS, Linux
pip install figrism
```

이 명령은 작업하는 폴더, 보통 프로젝트 저장소에서 실행합니다. `python -m venv .venv`는 자체 파이썬을 담은
`.venv` 폴더를 만들고, pip는 Figrism을 그 안의 `.venv\Lib\site-packages\figrism`(macOS, Linux에서는
`.venv/lib/python3.12/site-packages/figrism`)에 설치합니다. 이것이 정상입니다. 설치된 패키지이지 고쳐 쓸
사본이 아닙니다. 폴더는 건드리지 말고 git에서 빼 둡니다(`figrism init`이 쓰는 `.gitignore`가 빼 줍니다). 처음부터
다시 하려면 폴더를 지우고 명령을 다시 실행합니다. 새 터미널을 열 때마다 `figrism`을 쓰기 전에 활성화합니다.

특정 릴리스를 설치하려면 버전을 적습니다: `pip install figrism==0.6.0`. 릴리스마다 바뀐 내용은
[릴리스 페이지](https://github.com/ibs-CMG-NGS/figrism/releases)에 있습니다. 0.5.3보다 앞선 릴리스는 PyPI에 없습니다.
그런 릴리스나 아직 릴리스하지 않은 버전은 GitHub에서 설치합니다(Git 필요).

```bash
pip install "git+https://github.com/ibs-CMG-NGS/figrism@v0.6.0"
```

선택 기능은 대괄호 안에 이름을 씁니다. `workflow`(Snakemake), `docs`(이 문서 사이트 빌드), `test`(pytest)입니다.

```bash
pip install "figrism[workflow]"
```

## 설치 확인

```bash
figrism --version
figrism --help
```

`figrism --version`은 버전과 패키지를 불러오는 폴더를 보여 줍니다. 예: `figrism 0.6.0 (.../site-packages)`. `figrism renderers`와 `figrism layouts`는 프로젝트 저장소를 만들기 전에도 그릴 수 있는 그림과 배치를 보여 줍니다.
다음은 프로젝트 저장소와 첫 그림 만들기입니다: [튜토리얼: 첫 그림](../tutorials/first_figure.md).

## 프로젝트 저장소에 버전 고정

프로젝트 저장소 맨 위의 `requirements.txt`에 릴리스를 적어 두면, 공동 저자, 심사위원, 2년 뒤의 나 누구든 같은
Figrism을 설치합니다.

```text
figrism==0.6.0
```

```bash
pip install -r requirements.txt
```

`pip freeze`는 실제로 설치된 버전을 보여 줍니다. 그림마다 출처 기록에도 빌드에 쓴 코드가 남습니다.

## 업그레이드

0.4.x까지의 이름인 fig-atlas를 쓰고 있었다면 그 위에 설치하지 말고
[fig-atlas에서 옮겨 오기](move_from_fig_atlas.md)를 따르세요.

새 릴리스의 [변경 기록](https://github.com/ibs-CMG-NGS/figrism/blob/main/CHANGELOG.md)을 읽고,
`requirements.txt`의 버전을 바꾼 뒤 다시 설치합니다.

```bash
pip install --upgrade -r requirements.txt
figrism --version
figrism build --all --preflight
```

그림을 보내기 전에 다시 빌드해서 확인하세요. 새 릴리스는 기본값을 바꿀 수 있고, 무엇이 달라졌는지 검사가
알려 줍니다.

## AI 에이전트와 함께 쓸 때

위와 같이 릴리스를 설치합니다. 에이전트에게 Figrism 소스는 필요 없습니다. 에이전트는 프로젝트 저장소에서
일하고, 그곳에는 `figrism init`이 쓴 규칙 파일(`AGENTS.md`, Claude Code용 `CLAUDE.md`)이 있으며, 설치된 `figrism` 명령을
셸에서 또는 MCP 도구로 실행합니다([AI 에이전트 연결](ai_agents.md)). 규칙이 다루지 않는 것은
`figrism <command> --help`와 이 문서들이 답합니다. Figrism을 클론하는 것은 사람이든 에이전트든 Figrism 자체를
고칠 때뿐이며, 그때도 클론은 프로젝트 저장소 안이 아니라 옆의 별도 폴더에 둡니다. 그래야 프로젝트에서 실행하는
`figrism`이 계속 릴리스를 씁니다(마지막 표 참고).

## Figrism 자체를 고칠 때

Figrism을 고치려면 소스 사본을 *편집 가능(editable)* 모드로 설치해, 고친 내용이 바로 반영되게 합니다.

```bash
git clone https://github.com/ibs-CMG-NGS/figrism
cd figrism
pip install -r requirements.txt
pip install -e ".[docs,test]"
```

또는 `conda env create -f environment.yml`이 패키지를 편집 가능 모드로 설치한 환경 `figrism`을 만듭니다.
테스트는 `python -m pytest`로 돌립니다.

## 문제가 생기면

| 증상 | 원인과 해결 |
|---|---|
| `figrism: command not found` (Windows에서는 `'figrism'은(는) ... 인식되지 않습니다`) | 환경이 활성화되지 않았습니다. `conda activate figures`(또는 `venv` 활성화). `python -m figrism`도 `figrism`과 똑같이 동작합니다. |
| 설치 중 `git: command not found` | Git이 필요 없는 PyPI 설치(`pip install figrism`)를 쓰거나 Git을 설치하세요. |
| `figrism --version`이 예상과 다른 폴더를 보여 줌 | 파이썬이 다른 Figrism 사본을 찾았습니다. Figrism 소스 폴더 안에서 실행하면 흔히 생깁니다. 프로젝트 저장소에서 `figrism`을 실행하세요. |
| Windows에서 환경의 `python.exe`를 직접 실행할 때 DLL 오류 | 먼저 환경을 활성화하세요. 활성화해야 라이브러리 폴더(`Library\bin`)가 경로에 들어갑니다. |
| 검사가 대체된 글꼴을 보고함 | Arial을 설치하거나(Linux), 가진 글꼴을 쓰는 프리셋을 쓰세요. |
