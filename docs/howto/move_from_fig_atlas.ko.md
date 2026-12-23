# fig-atlas에서 옮겨 오기

Figrism은 0.4.x까지 fig-atlas라는 이름이었습니다. 프로젝트 저장소는 그대로 동작합니다. 옛 이름은 1.0까지
알아듣고, 그림도 똑같이 나옵니다. 조심할 것은 설치뿐입니다.

## 1. Figrism 설치

두 패키지 모두 `fig_atlas` 폴더와 `fa` 명령을 갖고 있습니다. fig-atlas 위에 Figrism을 설치하고 나중에
fig-atlas를 지우면 그 폴더와 명령도 함께 사라집니다. 그래서 새 환경을 만들거나
([Figrism 설치](install.md)), 옛 패키지를 먼저 지웁니다.

```bash
pip uninstall fig-atlas
pip install figrism
figrism --version
```

그 뒤에 `fa`나 `import fig_atlas`가 없다고 나오면 두 패키지를 겹쳐 설치했던 것입니다. 위의 `pip install` 줄에
`--force-reinstall --no-deps`를 붙여 다시 실행합니다.

## 2. 버전 고정 바꾸기

저장소의 `requirements.txt`에서 이름과 주소가 모두 바뀝니다.

```text
figrism==0.6.0
```

`v0.4.1`까지의 릴리스를 고정한 줄은 `fig-atlas`라는 이름을 그대로 씁니다. GitHub가 옛 저장소 주소를 이어 주므로
여전히 설치됩니다.

## 3. 이름을 비교하는 코드 찾기

모듈 이름을 글자로 다루는 코드는 옛 이름 지원으로 해결되지 않습니다. 아래 줄은 전에는 렌더러 25개를 셌지만
지금은 오류 없이 0개를 셉니다.

```python
sum(row["source"].startswith("fig_atlas_omics") for row in rows)
```

스크립트에서 따옴표 안의 `"fig_atlas`와 `"fa_`를 찾아 `figrism`과 `figrism_`으로 바꿉니다. 그런 다음 다시
빌드하고, 범례의 숫자를 지난 빌드와 비교합니다.

```bash
figrism build --all --preflight
figrism diff-figure <project>
```

## 4. 나머지는 편할 때 바꾸기

| 전 | 지금 | 그대로 두면 |
|---|---|---|
| `fa build` | `figrism build` | 1.0까지 동작, 안내 한 줄 표시 |
| `from fig_atlas import ...`, `fig_atlas_omics` | `from figrism import ...`, `figrism_omics` | 1.0까지 동작, `DeprecationWarning` 표시 |
| config의 `renderer: "fig_atlas.renderers:render_violin"` | `renderer: "figrism.renderers:render_violin"` | 1.0까지 동작 |
| 표식 파일 `.fig-atlas` | `.figrism` | 1.0까지 동작. 이 파일을 이름으로 찾는 스크립트는 함께 바꿔야 함 |
| `# fa: allow-literal`, 축 표시 `fa-allow:<name>` | `# figrism: allow-literal`, `figrism-allow:<name>` | 1.0까지 동작 |
| `FA_ROOT`, `FA_SCHEMA` | `FIGRISM_ROOT`, `FIGRISM_SCHEMA` | 1.0까지 동작 |
| 직접 만든 팩의 entry-point 그룹 `fig_atlas.renderers`, ... | `figrism.renderers`, ... | 1.0까지 동작 |

그림 안에 명령 이름을 적은 글자는 다섯 글자 길어집니다. 바꾼 뒤에는 그 그림을 눈으로 확인하세요. 글자가 상자를
넘쳐도 검사가 알려 주지 않을 수 있습니다.

## 5. AI 에이전트

MCP 도구 이름은 `figrism_build`, `figrism_list` 등입니다. 에이전트의 서버 설정에서 `fig_atlas`를 `figrism`으로
바꿉니다([AI 에이전트 연결](ai_agents.md)). `fa_build`처럼 도구를 하나씩 허용해 두었다면 새 이름으로 다시
허용합니다. 옛 이름으로 불러도 여전히 응답합니다.

## 바뀌지 않는 것

출처 기록과 스토리라인 개편 기록의 형식은 그대로라서, `figrism status`, `figrism lineage`,
`figrism diff-figure`는 fig-atlas가 쓴 기록을 읽습니다. 같은 데이터와 config로 다시 빌드한 그림은 같은
파일입니다.
