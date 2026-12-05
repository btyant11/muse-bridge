import streamlit as st
import requests
import time
from typing import List
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

# ==========================================
# 1. 页面配置与数据结构
# ==========================================
st.set_page_config(page_title="Gemini × Meta Muse 指挥台", page_icon="🤖", layout="wide")

class MuseTask(BaseModel):
    step_id: int
    instruction: str = Field(description="发给 Muse 的具体、无歧义的执行指令")
    requires_approval: bool = Field(description="是否涉及付款、发送外部消息、删除数据等高风险操作")
    reason: str = Field(description="为什么要执行这一步")

class ExecutionPlan(BaseModel):
    goal_summary: str
    tasks: List[MuseTask]

# 初始化会话状态（用于在点击按钮刷新页面时保留进度）
for key, default in {
    "plan": None,
    "current_idx": 0,
    "logs": [],
    "summary": None,
    "goal": "",
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

# ==========================================
# 2. 侧边栏：动态参数配置
# ==========================================
with st.sidebar:
    st.header("⚙️ 参数配置")
    gemini_api_key = st.text_input("Gemini API Key", type="password", placeholder="输入你的 Gemini Key")
    gemini_model = st.selectbox("规划模型", ["gemini-2.5-flash", "gemini-2.5-pro"])
    
    st.divider()
    muse_endpoint = st.text_input("Muse API Endpoint", value="https://api.meta.com/muse/v1/tasks")
    muse_api_key = st.text_input("Muse API Token", type="password", placeholder="输入你的 Meta Muse Token")
    mock_mode = st.toggle("🧪 模拟模式（不发起真实 Muse 请求）", value=True)
    
    st.divider()
    if st.button("🔄 重置当前任务", use_container_width=True):
        st.session_state.plan = None
        st.session_state.current_idx = 0
        st.session_state.logs = []
        st.session_state.summary = None
        st.rerun()

# ==========================================
# 3. 核心调用函数
# ==========================================
def plan_with_gemini(api_key: str, model_name: str, user_goal: str) -> ExecutionPlan:
    client = genai.Client(api_key=api_key)
    prompt = f"""
    你是任务总控大脑。请将以下用户目标拆解为一系列具体的步骤，交由个人 AI 助理 Meta Muse 去执行。
    要求：
    1. 每条指令必须清晰、具体、包含边界条件。
    2. 凡是涉及消费、对外发消息、修改重要日程的步骤，必须将 requires_approval 设为 True。
    
    用户目标：{user_goal}
    """
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ExecutionPlan,
            temperature=0.2,
        ),
    )
    return ExecutionPlan.model_validate_json(response.text)

def execute_muse_task(instruction: str, endpoint: str, token: str, is_mock: bool) -> dict:
    if is_mock:
        time.sleep(1.2)  # 模拟网络耗时
        return {"status": "success", "output": f"[模拟执行成功] Muse 已完成：{instruction}"}
    
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {"prompt": instruction, "mode": "autonomous"}
    response = requests.post(endpoint, json=payload, headers=headers, timeout=60)
    response.raise_for_status()
    return response.json()

def review_with_gemini(api_key: str, model_name: str, user_goal: str, logs: list) -> str:
    client = genai.Client(api_key=api_key)
    prompt = f"原始目标：{user_goal}\n执行日志：{logs}\n请简洁总结任务完成情况及后续建议。"
    response = client.models.generate_content(model=model_name, contents=prompt)
    return response.text

# ==========================================
# 4. 主界面：目标输入与执行监控
# ==========================================
st.title("🤖 Gemini × Meta Muse 协作指挥台")

user_goal = st.text_area(
    "🎯 输入你想完成的宏观目标：",
    value=st.session_state.goal,
    placeholder="例如：帮我查一下下周去东京的机票，把性价比最高的三趟整理到笔记里，并给同行朋友发个邮件确认时间。",
    height=100,
)

if st.button("🚀 生成计划并开始执行", type="primary", disabled=not gemini_api_key or not user_goal.strip()):
    st.session_state.goal = user_goal
    st.session_state.current_idx = 0
    st.session_state.logs = []
    st.session_state.summary = None
    with st.spinner("🧠 Gemini 正在拆解任务..."):
        try:
            st.session_state.plan = plan_with_gemini(gemini_api_key, gemini_model, user_goal)
            st.rerun()
        except Exception as e:
            st.error(f"规划失败：{e}")

if not gemini_api_key:
    st.info("👈 请先在左侧边栏填入 Gemini API Key。")

# ==========================================
# 5. 任务进度与审批流
# ==========================================
if st.session_state.plan:
    plan: ExecutionPlan = st.session_state.plan
    total_steps = len(plan.tasks)
    idx = st.session_state.current_idx

    st.subheader(f"📋 执行计划：{plan.goal_summary}")
    st.progress(min(idx / total_steps, 1.0), text=f"进度：{idx} / {total_steps}")

    # 展示已处理的步骤日志
    for log in st.session_state.logs:
        if log["status"] == "success":
            st.success(f"**步骤 {log['step_id']} 完成**：{log['output']}")
        elif log["status"] == "skipped":
            st.warning(f"**步骤 {log['step_id']} 已跳过**：{log['instruction']}")
        else:
            st.error(f"**步骤 {log['step_id']} 出错**：{log['error']}")

    # 处理当前步骤
    if idx < total_steps:
        task = plan.tasks[idx]
        if task.requires_approval:
            with st.container(border=True):
                st.warning(f"⚠️ **步骤 {task.step_id} 需要人工审批**（{task.reason}）")
                st.markdown(f"**即将发送给 Muse 的指令：**\n> {task.instruction}")
                col1, col2 = st.columns(2)
                if col1.button("✅ 批准执行", type="primary", use_container_width=True):
                    with st.spinner("Muse 正在执行..."):
                        try:
                            res = execute_muse_task(task.instruction, muse_endpoint, muse_api_key, mock_mode)
                            st.session_state.logs.append({"step_id": task.step_id, "status": "success", "output": res.get("output", str(res))})
                        except Exception as e:
                            st.session_state.logs.append({"step_id": task.step_id, "status": "error", "error": str(e)})
                    st.session_state.current_idx += 1
                    st.rerun()
                if col2.button("🛑 跳过此步", use_container_width=True):
                    st.session_state.logs.append({"step_id": task.step_id, "status": "skipped", "instruction": task.instruction})
                    st.session_state.current_idx += 1
                    st.rerun()
        else:
            # 安全步骤自动执行
            with st.spinner(f"⚙️ 正在自动执行步骤 {task.step_id}：{task.reason}..."):
                try:
                    res = execute_muse_task(task.instruction, muse_endpoint, muse_api_key, mock_mode)
                    st.session_state.logs.append({"step_id": task.step_id, "status": "success", "output": res.get("output", str(res))})
                except Exception as e:
                    st.session_state.logs.append({"step_id": task.step_id, "status": "error", "error": str(e)})
            st.session_state.current_idx += 1
            st.rerun()

    # 所有步骤完成后，生成最终总结
    else:
        if st.session_state.summary is None:
            with st.spinner("📊 Gemini 正在汇总最终报告..."):
                st.session_state.summary = review_with_gemini(
                    gemini_api_key, gemini_model, st.session_state.goal, st.session_state.logs
                )
            st.rerun()
        st.divider()
        st.subheader("📊 最终执行汇报")
        st.markdown(st.session_state.summary)
