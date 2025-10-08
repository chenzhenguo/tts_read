# TTS 文本转语音系统

基于微软 Azure TTS API 的文本转语音工具，提供桌面应用和Web界面两种使用方式。

## 功能特性

- ✅ 支持多种语音和语言
- ✅ 可调节语速、音调、语音风格
- ✅ 剪切板自动读取（桌面版）
- ✅ 配置自动保存
- ✅ 支持音频下载（Web版）

## 使用方法

### 方式一：桌面应用 (tts.py)

**依赖安装：**
```bash
pip install requests pyperclip pygame
```

**运行：**
```bash
python tts.py
```

**功能：**
- 点击"读取剪切板并朗读"自动播放
- 或手动输入文本后点击"朗读上方文本"
- 支持停止播放
- 配置保存到 config.json

### 方式二：Web界面 (tts.html)

**运行：**
直接在浏览器中打开 tts.html 文件

**功能：**
- 输入文本并选择语音
- 在线播放或下载音频
- 支持导出配置到阅读器

## 配置说明

### API Key
需要在 `config.json` 或界面中设置有效的 API Key。

### 当前配置
```json
{
    "api_key": "CZG123456",
    "voice": "Adri (女) - af-ZA",
    "style": "general",
    "rate": 19,
    "pitch": 0
}
```

## API 地址

- 语音列表：`https://tts.fahu.workers.dev/voices`
- TTS转换：`https://tts.fahu.workers.dev/tts`

## 项目结构

```
.
├── tts.py          # 桌面应用（Tkinter + pygame）
├── tts.html        # Web界面
├── config.json     # 配置文件
└── README.md       # 使用说明
```

## 测试运行

**测试桌面应用：**
```bash
python tts.py
```

**测试Web界面：**
```bash
# 使用Python自带的HTTP服务器
python -m http.server 8000
# 然后浏览器访问 http://localhost:8000/tts.html
```
