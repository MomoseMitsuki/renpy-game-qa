# Ren'Py Game QA

面向 Ren'Py 原生游戏和移植项目的中文 Codex Skill。**每轮只验收一个界面，先截图建表，再逐控件做端到端测试（E2E），最后独立查漏。** 一轮结束后保留进度，下次从未完成的那一项继续。

移植项目以同一发行版本的原作为准，源引擎不限。即使两作出自同一家公司、使用同一引擎，也要重新确认菜单、按钮状态和解锁条件。原生项目按本作设计验收。

[查看 Skill](SKILL.md) · [单页测试流程](references/gui.md) · [通用用例库](references/cases.md) · [记录工具](references/tracking.md)

## 开始第一轮

将整个仓库放入 Codex 能识别的技能目录，保留 `renpy-game-qa/SKILL.md` 这一层级。假设你的技能目录是 `$HOME/.codex/skills`，首次安装可运行以下命令。

~~~sh
git clone https://github.com/MomoseMitsuki/renpy-game-qa.git "$HOME/.codex/skills/renpy-game-qa"
~~~

如果同名目录已经存在，先核对本地修改。安装后重新启动 Codex，在游戏项目中指定两个版本的启动入口、目标平台和可使用的测试进度。先[隔离存档、偏好和解锁数据](references/execution.md)，尤其要保护玩家的正式存档。

**第一次可以这样说**

~~~text
$renpy-game-qa 这轮只测 Windows 移植版的标题界面。
原版和移植版分别在 original/ 和 port/，用独立测试进度。
先截两边的图，把所有控件和状态列成表，再逐项实测。
测到设置入口时，只检查去向、转场、声音和返回后的焦点。
完成独立复查后，交付勾选表、问题证据和下次起点，先停在这里。
~~~

**下一轮可以接着说**

~~~text
$renpy-game-qa 继续上次的进度。先核对构建和待补测项。
如果标题页已经验收完成，这轮只测设置里的字体页签。
~~~

原生项目请注明「原生 Ren'Py」，并给出设计依据。移植项目暂时缺少原版时，仍能实测功能，涉及还原度的项目保留待核实。

## 一个界面怎么验收

1. **留原图。** 从玩家正常入口进入，先截操作前的画面。展开下拉框、翻页、滚动、切换进度后补图，保留弹窗、锁定项和悬停才出现的控件。
2. **列清单。** 将[控件表](assets/gui.csv)和[状态与转场表](assets/gui-flow.csv)复制到仓库外的测试目录。控件表一控件一行，同一按钮在不同条件下的反应按场景分行记录。保留模板表头，工具会在验收报告里生成「通过」栏。用实际输入寻找透明热区、快捷键和遮罩下的误触。
3. **逐项实测。** 从真实输入跟到最终结果。例如选字体后要回正文看字形和换行，重启、读旧档后再核对。单元测试、变量变化和预览高亮只能辅助定位。
4. **独立查漏。** 收起首轮清单，换个顺序重新进入、截图和清点，再将[复查表](assets/gui-review.csv)与首轮双向核对。发现新控件、状态或路径就补表、补测、再复查。
5. **保存进度。** 将[界面进度表](assets/page-progress.csv)保存在测试目录，记录已通过数、已盘点数、证据、阻塞原因和下次入口。为了验证当前操作而路过的页面，另排轮次验收。

### 标题页的「继续」能打勾吗？

假设已在某一版本的原作中确认「无档时显示但禁用，有档时恢复最近进度」。下面是虚构的报告节选，用来说明判定方式。其他作品可能直接隐藏这个按钮。

| 控件 | 本轮已验证的行为 | 复查与缺口 | 通过 |
| --- | --- | --- | :---: |
| 继续 | 无档时拒绝输入，有档时恢复到正确台词 | 删掉最后一个测试档后，尚未核对按钮何时重新禁用 | |
| 设置 | 从标题进入正确页签，返回后焦点恢复 | 两页清单已独立复查对齐，适用状态、往返录屏、声音与 E2E 证据均已复核 | √ |

「继续」仍需补测最后一种条件。**只有控件的全部适用场景都通过，证据齐全且独立复查无遗漏，才打 √。** 失败、部分、阻塞和未测都留空，另写原因。

如果本轮只路过设置页，目标页尚未盘点和复查，就先给「设置」入口记待补测。等后续轮次补齐两页记录，再回填上表的勾。这个勾只覆盖标题页的入口，设置页内的控件仍需分别验收。

## 原版和移植版怎么对照

固定版本、语言与补丁、剧情位置、等价进度、输入方式和相关设置。两边分别采集，按同一个输入或剧情事件对齐。功能是否可用、与原版是否一致、经确认的适配差异分别报告。

| 对照项目 | 要确认的细节 |
| --- | --- |
| [按钮状态](references/gui-flows.md) | `sensitive` 在什么条件下接受或拒绝操作？`active` 在原作中表示当前项、按下还是模式运行？实测进入、保持和解除时机，分别检查悬停、焦点、选中及禁用组合。 |
| [同条件截图](references/visual-proof.md) | 原版在左，移植版在右。每页、每个按钮的适用状态分别截图。原版隐藏时也检查原位置是否残留热区。 |
| [转场录屏](references/visual-proof.md) | 进入、返回、取消和直切分别录制。按实际时间戳逐帧对照全程，核对方向、时长、叠层、残影和恢复输入的时刻。首尾截图无法证明过程一致。 |
| [声音实录](references/audio-proof.md) | 先验证采集正常，再交替听两版实际混音。逐项听悬停、点击、取消、禁用、语音重播、BGM 切换与淡入淡出。原版没有新增声音的地方也要检查误响。 |

## 整作分轮测什么

[通用用例库](references/cases.md)包含 18 组、159 条候选用例。先按[本作实际功能](references/discovery.md)确定要测的对象，再用用例库查漏。覆盖率按本作的控件、路线、条目等分别统计。

| 范围 | 重点 |
| --- | --- |
| [设置与字体](references/settings.md) | 逐项检查操作边界、实际效果、关联影响、撤销恢复、重进重启、读旧档。每个独立选项、角色音量、试听和恢复默认都要登记。 |
| [存读档与历史](references/journeys.md) | 在隔离进度中测试新建、查看、读回、覆盖、删除与取消，核对锁定、翻页、快速档和自动档。历史逐行核对文本、语音重播、回跳及恢复。 |
| [四类鉴赏](references/gallery.md) | 从总入口到分区、条目和差分，分别验证未满足条件、自然解锁与重启后保留。逐张看 CG，完整观看剧情回想，逐首核对 BGM 解锁并听完或越过循环点，完整播放 OP、MV、ED。 |
| [TIPS](references/tips.md) | 有提示系统时逐条验证何时显示哪一条、何时不应出现。查实际加载的原版素材与图集区域，核对进场、停留、离场、打断和连发。 |
| [剧情、独有玩法与成品](references/cases.md) | 逐线核对选择、分支、结局、演出、自动和快进。为独有玩法补用例，按目标平台复测交付包，最后做跨页回归和整作查漏。 |

## 记录工具

`scripts/qa.py` 生成清单、校验记录并汇总报告。**实机操作、截图、录屏、录音和内容复核需要另行完成。** 脚本不会启动游戏，也无法替你判定画面或声音是否一致。

<details>
<summary>用 Python 试跑一份导航清单</summary>

在仓库根目录运行。基础清单只用 Python 3 标准库，每轮选一个尚不存在的输出目录。

~~~sh
python -B -X utf8 scripts/qa.py plan ../qa-runs/title-01 --build "Demo v1" --platform "Windows" --groups NAV
python -B -X utf8 scripts/qa.py report ../qa-runs/title-01 --out ../qa-runs/title-01/report.md
~~~

打开 `../qa-runs/title-01/`，可以看到 `plan.json`、`checks.csv` 和 `report.md`。这份演示只列出导航候选项，初始状态均为「未测」。

</details>

<details>
<summary>建立正式的 GUI 计划并检查漏项</summary>

复制并填写 [gui.csv](assets/gui.csv) 和 [gui-flow.csv](assets/gui-flow.csv)，分别登记截图路径和原版依据文件。相对路径以对应 CSV 所在目录为起点。本例假设输入表放在仓库外的 `../qa-input/`。请替换示例版本和平台。

~~~sh
python -B -X utf8 scripts/qa.py plan ../qa-runs/title-02 --build "Port v1" --platform "Windows" --gui ../qa-input/gui.csv --flows ../qa-input/gui-flow.csv --original "Original v1 Windows"
~~~

- 单独传 `--gui` 只生成盘点草稿。原生项目将 `--original "Original v1 Windows"` 换成 `--native`。
- 按需用 `--gallery` 加入[鉴赏清单](assets/gallery.csv)，用 `--tips` 加入[提示规则表](assets/tips.csv)。
- 逐项实测并填写生成的检查表、状态与转场记录及适用的视听证据。独立重走后填写 [gui-review.csv](assets/gui-review.csv)，再生成验收报告。

~~~sh
python -B -X utf8 scripts/qa.py report ../qa-runs/title-02 --review ../qa-input/gui-review.csv --require-complete --out ../qa-runs/title-02/report.md
~~~

`--require-complete` 用于 GUI 计划。存在未通过控件或复查缺口时，会保留报告并以非零状态退出。具体字段见[记录说明](references/tracking.md)。

</details>

[逐帧对照工具](scripts/compare_frames.py)需要 PyAV 和 Pillow，可在独立 Python 环境运行 `python -m pip install av Pillow`。[录音对照工具](scripts/compare_audio.py)使用标准库读取整数 PCM WAV。两者都以实际采集的文件为输入。

> 请把游戏、存档、测试目录和报告保存在仓库外。报告可能包含本机路径，视听证据也可能包含游戏素材和私人信息。分享前请先检查内容与授权范围。
