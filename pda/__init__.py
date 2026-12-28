import os
# LiteLLM 默认会在导入时联网拉价格表，本地工具不需要
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
