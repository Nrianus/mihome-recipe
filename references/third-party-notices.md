# 第三方来源

本 Skill 为单目录集成，内嵌以下公开项目的必要部分并调整了调用路径：

- `xhs-reader`：原作者嘉然，来源
  `https://github.com/Jiaranbb/xhs-reader`。使用 `scripts/xhs_extract.py`、
  小红书账号安全门禁和公开页面提取参考；遵循随包附带的
  [`xhs-reader-license.txt`](xhs-reader-license.txt)（CC BY-NC 4.0），仅限非商业用途。
- `video-analyzer`：功能范围参考
  `https://github.com/zrong/skills/tree/main/video-analyzer`。该仓库未声明软件许可证，
  因此本发布包不复制其源文件；`scripts/video_analyzer.py` 是本 Skill 的独立实现。
- `recipe-scout`：来源
  `https://github.com/dvcrn/openclaw-skills-marketplace/tree/main/plugins/cylqqqcyl--recipe-scout/skills/recipe-scout`。
  将结构化菜谱来源优先级与防止臆造规则合并进本 Skill。
- `平方萌萌哒` 字体：版权方为平方造字，Version 1.00（2022-05-29），
  PostScript 名 `pingfangmenmenda`。字体文件内嵌于
  `assets/fonts/PingFangMengMengDa.ttf`，MD5 为
  `041139e6b536754551e6bb70e3e71feb`。来源与作者声明见
  `https://fonts.zeoseven.com/items/506/` 和
  [`pingfang-mengmengda-license.txt`](pingfang-mengmengda-license.txt)。

不得移除来源说明、字体版权/许可副本，或把 `xhs-reader` 的内嵌部分用于商业用途。
