"""Opt-in only. Each selected test can incur up to two billed requests."""
import json
import os
from pathlib import Path

import pytest

from app.services.analyze import analyze_transcript

pytestmark = pytest.mark.skipif(os.getenv("RUN_QWEN_TESTS") != "1", reason="paid API disabled")


@pytest.mark.parametrize("mode", ["auto", "custom"])
def test_real_selection(mode):
    path = os.getenv("ANALYSIS_TRANSCRIPT")
    if path:
        segments = json.loads(Path(path).read_text(encoding="utf-8-sig"))["segments"]
    else:
        texts = [
            "决策树像一连串问题，比如是否下雨。根据不同答案，我们走向不同的分支。",
            "如果下雨就带伞，如果没下雨就不带。这两个最终决定，就是决策树的叶子节点。",
            "下面讲随机森林。训练时随机抽取不同样本和特征，得到许多各有差异的树。",
            "做分类时让每棵树各投一票，选择得票最多的类别，降低单棵树判断失误的影响。",
        ]
        segments = [dict(id=i, start=i*15, end=(i+1)*15, text=t) for i, t in enumerate(texts)]
    result = analyze_transcript(segments, dict(
        mode=mode, target_duration=30, max_clips=1,
        instruction=os.getenv("ANALYSIS_TOPIC", "提取决策树的下雨带伞例子") if mode == "custom" else "",
    ))
    print(json.dumps(result, ensure_ascii=False))
    assert len(result["clips"]) == 1
