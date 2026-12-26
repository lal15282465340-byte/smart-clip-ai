# 智剪 AI 选片模块

4 号 ormkorn 维护 `backend/app/services/analyze.py`。从 backend 运行 Python 3.11。公共依赖已锁定 `openai==3.76.1`。测试使用仓库已有的 pytest、Pydantic 和 python-dotenv。

## 离线验证

```powershell
cd backend
python -m pip install -r requirements-test.txt openai==3.76.1
python -m pytest -q ../tests/test_analyze.py
```

默认不请求模型。全组回归需要 PATH 可用的 FFmpeg 和 ffprobe，执行 `python -m pytest -q backend_tests ../tests`。CI 同时收集 backend_tests 和 tests，禁用付费测试。

## 真实验证

在 backend/.env 本地填写 LLM_API_KEY、LLM_BASE_URL（百炼工作空间对应的 HTTPS OpenAI 兼容地址）、LLM_MODEL=qwen-plus。密钥与地域须匹配。检查账单和全组剩余额度，按机器分配 LLM_CALL_LIMIT 和 LLM_BUDGET_CNY。默认上限分别为 100 次、3 元（全组共用，切勿每台机器各用 3 元），包含历史记录及重试。禁止提交 .env。整条流水线启用 CLIP_MODE=real，直接运行以下付费测试不受 CLIP_MODE 控制。

确认允许发送文本和付费后，在 backend 目录执行。每个用例最多两次请求，首次可把没有历史记录的测试机 LLM_CALL_LIMIT 设为 1。

```powershell
$env:RUN_QWEN_TESTS = "1"
try {
    python -m pytest -q -s ../tests/test_analyze_real.py -k auto
} finally {
    Remove-Item Env:RUN_QWEN_TESTS
}
```

用 custom 替换 auto 测试指定主题。默认输入四句教学示例。设置 ANALYSIS_TRANSCRIPT 为 3 号提供的 transcript.json 路径，并设置 ANALYSIS_TOPIC 为样片中的实际主题，可对接真实素材。只使用批准上传的字幕。人工核对返回片段是否完整、相关，保存脱敏结果给 6 号。

## 输入输出与错误

调用 `analyze_transcript(segments, options)`。输入 segments 是按时间排序的句子列表，编号从 0 连续递增。自动模式评估完整性、信息量、吸引力、开头清晰度。自定义模式优先匹配 instruction。提示词在 SYSTEM 和 RULES。示例均为离线数据。

- 自动模式 `{"mode":"auto","max_clips":1,"target_duration":30}` 可返回 `{"clips":[{"start_segment":2,"end_segment":3,"title":"随机森林如何投票","reason":"解释了多棵树的分类过程","score":91}],"message":""}`。
- 自定义模式 `{"mode":"custom","instruction":"提取决策树例子"}` 可返回 `{"clips":[{"start_segment":0,"end_segment":1,"title":"带伞与决策树","reason":"用天气说明决策分支","score":92}],"message":""}`。
- 无匹配返回 `{"clips":[],"message":"未找到相关讲解"}`。末句包含在内，按真实时间验证 20–90 秒和片段互不重叠。请求正文超过约 100 KB 时提示缩短。超时配置 45 秒，关闭 SDK 重试，临时错误或非法结果最多补发一次。失败抛出后端 Problem，不返回模拟结果。

## 用量核对

每次请求前在 backend/data/analysis_usage.sqlite3 预留一次额度。只保存时间、状态、token 数和估算金额。按手册北京非思考模式示例费率，每百万输入、输出 token 分别按 0.8、2 元估算。未得到 usage 时保留基于请求字节数和最大输出的预估，空 token 不代表免费。不同地域、价格变更及平台实际扣费以百炼账单为准。计数按本机数据库累计，多机需人工合计，不提供平台硬限额。

在 backend 目录首次调用后查询汇总。

```powershell
python -c "import sqlite3; db=sqlite3.connect('file:data/analysis_usage.sqlite3?mode=ro',uri=True); print(db.execute('SELECT state,count(*),sum(input_tokens),sum(output_tokens),sum(cny) FROM calls GROUP BY state').fetchall())"
```

## 选片时长与上下文

后端按每句真实时间计算合法的末句范围，给出最接近目标时长的建议。自定义模式仅返回一个 5 秒以上、不到 20 秒的片段时，保留原句并尝试补入相邻语句，选择总时长 20–30 秒的最短区间。补充时不跨越超过 3 秒的停顿，并在推荐理由中标明。仍不符合约定时执行原有校验与重试，不拼接不连续片段。
