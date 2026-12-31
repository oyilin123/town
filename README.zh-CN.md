# 模拟村庄（AI Town）

[English](README.md) | **简体中文**

一个生活模拟网页游戏。你住在一座秋天的小镇上，打字或说话就能和居民聊天。他们按自己的性格回答，记得你做过的事，
也过着自己的日子。打开**上帝模式**，写一句话就能改变小镇：修路、盖房、搬来新邻居。

| 小镇 | 酒馆里 | 坐下打二十一点 |
|---|---|---|
| ![地图](docs/town_preview.png) | ![酒馆](docs/screenshots/tavern.jpg) | ![二十一点](docs/screenshots/blackjack.jpg) |

在线试玩：https://ai-town-dot-project-12b43069-ce6d-4297-80b.uc.r.appspot.com

## 怎么玩

- **走路**：点地图上的地方，或用 WASD / 方向键。走到门口就能进屋。
- **聊天**：在下面的输入框打字，或点麦克风说话（Chrome、Edge）。安静 5 秒自动结束。
- **过日子**：要吃饭、睡觉、挣钱、找乐子。一直饿着，游戏会结束。
- **上帝模式**：把输入框左边从 Me 切到 God，例如"往西延伸一条路，在路旁盖一个酒馆，搬来三个新居民"。
- **二十一点**：进酒馆，点绿色牌桌，和当时在场的居民打。拿不准就点别人头上的"?"。
- **让居民更聪明**：点 🤖 填自己的 Gemini 或 Claude 密钥，密钥保存在你的浏览器里。不填也能玩，居民会用现成的台词。

## 里面有什么

- 开局有 **33 个居民、33 个地点**，其中三个是上学的孩子。每个人有家、工作、性格、作息、朋友和对头。
- **对话**：AI 只提出想做什么，由 Python 检查后才执行。没有密钥时用关键词规则。
- **记忆**：小事会慢慢忘掉；求婚、婚礼、心碎、结仇这类大事不会随时间淡忘。每人最多记 60 条，满了先丢闲聊。
- **上帝模式**用检索（RAG）查游戏自己的规则，并有评测，见 [evals/god](evals/god)。
- 友情、恋爱、结婚、生病、去世和葬礼；节日、天气、音乐；可以走进去的房间、公园、泳池、农场和墓地。
- **存档**：每个账号一座小镇，互不影响，换电脑登录也能接着玩。访客不用注册，进度只存在浏览器里。

## 在自己电脑上运行

需要 Python 3.12，不需要 Google 账号。
```powershell
git clone https://github.com/oyilin123/town.git
cd town
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest
.\.venv\Scripts\python.exe main.py
```
打开 http://127.0.0.1:8080 ，注册后就能玩。存档在 `.local_save/saves.json`，重启不会丢。

跑测试：`.\.venv\Scripts\python.exe -m pytest -q`

## 代码结构

```
浏览器   app/templates, app/static/js     地图、房间、动画、牌桌、语音输入
   ↓ JSON 接口
Flask    app/api.py                       每个请求是一次经过检查的改动
   ├─ brain.py, rag.py                    AI（规则 / Claude / Gemini）和检索
   ├─ god.py, godworld.py, townmap.py     上帝指令 → 路、房子、人
   ├─ life.py, routine.py, social.py …    需求、作息、友情、记忆、恋爱
   └─ cards.py                            二十一点
   ↓ 存储接口
内存（测试） · 本地文件（自己电脑） · Firestore（云端）
```

搭建 Google Cloud、部署、换图片和加居民的步骤，以及其他技术文档，见[英文说明](README.md)。

## 致谢

音乐大多来自 Kevin MacLeod（[incompetech.com](https://incompetech.com)，CC BY 4.0），一首录音来自 Laurens Goedhart（CC BY 3.0），
其余为公有领域或 CC0（Musopen）。每首曲子的作者、授权和来源见
[music.json](app/static/assets/music/music.json)，游戏里的 "Music credits" 也能看到。
图片由 Google Flow 和 Gemini 生成，再用 `scripts/` 里的脚本裁切拼合。
