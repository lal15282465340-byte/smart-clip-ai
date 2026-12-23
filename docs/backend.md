# 2 号后端启动与验收

## 在队友电脑上运行

安装 Python 3.11、FFmpeg，确保 ffmpeg 和 ffprobe 都能在终端调用。在项目根目录打开 PowerShell。

~~~powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pytest -q backend_tests
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

只启动一个进程。按 Ctrl+C 退出。访问 [Swagger](http://127.0.0.1:8000/docs)，若外部静态资源未加载，可用下方命令直接验证。127.0.0.1 是每台电脑自身地址。前端开发先在同一台机器启动后端，Vite 代理设置见 [接口约定](contract.md)。

## 模拟验证

默认 CLIP_MODE=mock。将一段至少 60 秒的 MP4 命名为 demo.mp4，在该视频所在目录打开第二个 PowerShell 窗口。

~~~powershell
$job = curl.exe -sS -F "file=@demo.mp4" -F "mode=auto" http://127.0.0.1:8000/api/videos | ConvertFrom-Json
$url = "http://127.0.0.1:8000/api/jobs/$($job.job_id)"
Invoke-RestMethod $url
# 等待 completed 后再查结果
Invoke-RestMethod "$url/results"
~~~

自定义模式增加 instruction 表单项并将 mode 改为 custom。Mock 固定使用样例，不能验证语义。若尚未合入 edit.py，预期结果是 is_mock=true、clips=[]，并明确提示未生成视频。剪辑模块就绪后会自动调用它，届时使用 6 号配套样片。数据保存在 backend/data/jobs，开发版不会自动清理，请注意磁盘空间。

## 切到真实模式前

1. 合并 3、4、5 号模块，依次核对 [签名](contract.md)。各模块实际验证过的额外依赖由 2 号统一追加。目前 requirements.txt 只包含后端运行依赖。
2. 主机准备好模型、FFmpeg、中文字体，由 4 号在本地配置 API。不要把密钥放入提交或截图。检查系统环境变量是否覆盖 .env。
3. 设置 CLIP_MODE=real 后重启。确认额度再上传授权素材。依次验证自动、自定义、无匹配、无声、下载、拖动播放、字幕和音画。真实模式缺少模块会失败。
4. 6 号在主机复验通过后再标记演示版本。服务仅供本机和可信团队开发环境使用，没有登录和访问控制。

## 首次本地验证记录

Python 3.11.16，Windows。23 项后端测试通过。测试替身覆盖转写、分析和剪辑调用，实际使用 FFmpeg 生成临时视频，并验证双片输出、Range 206 及 SRT 下载。另用 61 秒合成视频通过本地 HTTP 检查 /docs、两种模式的 202 上传、状态和结果查询。没有调用付费接口。Starlette 测试客户端提示未来版本将切换 HTTP 客户端，当前锁定版本可运行。

真实语音识别、主题相关性、字幕观感和最终主机验收仍待团队完成。

## 主分支与自动检查

所有成员从最新的 main 切出个人分支，推送后向 main 提交 PR。仓库所有者负责最终合并，自己的 PR 也必须通过检查。主分支禁止直接推送、强推和删除。合并前同步最新 main，解决所有评审对话，等待 backend-tests 通过。无需额外一位同学批准。提交修改后检查会重新运行。

GitHub Actions 在分支推送和针对 main 的 PR 上分别执行，同一提交可能显示两次运行。检查在 Ubuntu、Python 3.11 和 FFmpeg 上安装依赖，运行 pip check、编译 app 并执行 backend_tests。测试依赖合成媒体与模块替身，不调用付费 API。查看 Actions → Backend CI 中失败的步骤，按上面的 PowerShell 命令在本机复现。不要提交密钥、模型、用户视频或数据库。

新增检查覆盖请求体大小、队列故障、串行处理、服务重启和成品格式。单个上传文件仍限制 300 MiB，整个表单多留 1 MiB。成品必须符合请求的横竖屏尺寸，采用 H.264、yuv420p，原视频有音轨时需输出 AAC。尚需人工核对字幕同步、原声质量及选片语义。测试不覆盖前端构建或其他成员的独立脚本。
