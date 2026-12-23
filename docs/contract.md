# 智剪 AI · 团队接口约定 v1

2 号维护本文件、backend/app/models/schemas.py 及公共依赖。变更先同步全组。Python 3.11，从 backend 目录启动，使用 app 包导入。前端 Node 22 LTS、Vue 3、Vite、Element Plus，将 /api 和 /outputs 代理到 http://127.0.0.1:8000 。接口示例见 /docs 。

## HTTP

POST /api/videos 使用 multipart/form-data。file 为 MP4 或 MOV，最多 300 MiB，建议 1–15 分钟。mode 默认 auto，可选 custom（instruction 必填）。instruction 默认空，target_duration 为 30、60、90 之一，默认 60。max_clips 为 1–3，默认 3。aspect_ratio 默认 9:16，可选 16:9。subtitles 默认 true。返回 202 和 {"job_id":"UUID","status":"queued"}。格式、参数、大小错误见 4xx 的 detail。

GET /api/jobs/{job_id} 返回 job_id、status、progress、message、error_message（默认 null）、is_mock。每秒轮询一次。queued 0 → transcribing 15 → analyzing 45 → editing 70–95 → completed 100。failed 时停止并显示错误。重启中断的任务需重新提交。

GET /api/jobs/{job_id}/results 返回 job_id、clips、message、is_mock。未完成或失败 409，任务不存在 404。无匹配为 completed、空数组及原因。模拟状态需显著标记。单条示例（用实际 UUID 替换 ID）：

~~~json
{"clip_id":"clip_01","title":"决策树原理","reason":"讲解完整","score":90,"start":0,"end":30,"duration":30,"video_url":"/outputs/ID/clip_01.mp4","subtitle_url":"/outputs/ID/clip_01.srt"}
~~~

GET /outputs/{job_id}/{filename} 仅开放已完成结果的 MP4、SRT，支持 Range。前端直接使用相对链接。

## 同步模块

三个文件放在 backend/app/services/。options 是去掉 file 的表单字典，数字和布尔已转型。时间单位为浮点秒。异常直接抛出，不泄露密钥。所有路径由调用者提供，禁止写死盘符。

- 3 号 transcribe.py 实现 transcribe_video(video_path: str, work_dir: str) -> dict。写 UTF-8 source.srt，返回 {"segments":[{"id":0,"start":0,"end":30,"text":"决策树原理"}]}。编号从 0 连续，按时间排序。无语音返回空数组。
- 4 号 analyze.py 实现 analyze_transcript(segments: list[dict], options: dict) -> dict。返回 {"clips":[{"start_segment":0,"end_segment":0,"title":"决策树原理","reason":"讲解完整","score":90}],"message":""}。末句包含在内，评分 0–100，连续片段 20–90 秒，互不重叠，不足不补。无匹配请填写 message。
- 5 号 edit.py 实现 create_short_video(video_path: str, start: float, end: float, segments: list[dict], output_dir: str, clip_id: str, options: dict) -> dict。接收完整 segments，返回 video_path、subtitle_path 的绝对路径和实测 duration。文件名 clip_01.mp4、clip_01.srt 等。关闭烧录仍提供字幕。默认 720×1280，横屏 1280×720，保留原声。
- 6 号提供 tests/fixtures 下的 transcript.json、clips.json、results.json 和单独共享的至少 60 秒样片。模拟模式优先读取前两个 JSON，缺失时使用内置成对示例。未接剪辑模块时仅提示流程进度，不生成成品。

2 号在 backend/data/jobs/<job_id>/ 保存 input.mp4 或 input.mov、transcript.json、clips.json。3 号写 source.srt，5 号写 output/。统一 backend/.env，禁止上传密钥、模型和视频。

## 协作

从 main 新建各自分支。1–6 号依次用 feature/frontend、feature/backend、feature/asr、feature/analysis、feature/edit、feature/qa-deploy。每天先提交或暂存，再 git fetch origin 和 git merge origin/main。17 点前向 main 提 PR，附测试命令、结果和新依赖版本，6 号验收，2 号统一合并。冲突由原作者处理。
