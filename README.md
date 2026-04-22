# Local Image Compressor

一个本地桌面图片工具，目标是解决两类需求：

- 无损压缩 `PNG`
- 批量格式转换，例如 `TGA -> PNG`、`TGA -> JPG`
- 极致体积压缩，重点优化 `PNG / JPG`

## 功能

- 支持选择单个文件或整个文件夹
- 支持批量扫描子目录
- 支持输出为 `保持原格式 / PNG / JPG / WEBP`
- 支持保留原始目录结构
- PNG 默认使用无损重编码压缩
- 提供 `标准 / 极致体积` 两套压缩预设
- 支持设置最大长边，必要时通过缩尺寸进一步减小体积
- PNG 在极致模式下支持降色输出为索引色 PNG
- WEBP 支持无损或有损输出
- JPG 输出时自动处理透明背景

## 重要说明

- `PNG` 是无损输出，适合做真正的无损压缩。
- 如果你要 `极致体积`，`PNG` 需要靠 `降色 + 缩尺寸` 才会明显变小。
- `JPG` 天生是有损格式，所以把 `TGA / PNG` 转成 `JPG` 不可能是无损的。
- `WEBP` 既可以无损，也可以有损。
- 动画图片（例如多帧 GIF / WEBP）当前会跳过并提示失败。

## 运行

```powershell
python -m pip install -r requirements.txt
python app.py
```

## 使用方式

1. 点击“选择文件”或“选择文件夹”
2. 设定输出目录
3. 选择输出格式
4. 点击“开始处理”

如果你想把大量 `tga` 统一转成 `png`，直接把输出格式选成 `PNG 无损` 即可。

如果你想优先追求体积：

1. 照片类图片优先输出 `JPG`
2. 图标、贴图、带透明背景素材优先输出 `PNG`
3. 把预设切到 `极致体积`
4. `JPG` 常用质量区间是 `20-45`
5. `PNG` 常用降色区间是 `256 / 128 色`
6. 再配合设置 `最大长边`，通常会比单纯调质量更有效

## 测试

```powershell
python -m unittest discover -s tests -v
```

## 打包成 EXE

先安装打包依赖：

```powershell
python -m pip install -r requirements-build.txt
```

然后执行：

```powershell
.\build.cmd
```

生成结果默认在：

```text
dist\LocalImageCompressor.exe
```

如果你只想做一次快速冒烟测试，也可以执行：

```powershell
python app.py --self-test
```
