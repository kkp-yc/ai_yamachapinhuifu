import streamlit as st
import requests
import html

# ========== API 地址配置 ==========
BASE_URL = "http://localhost:8501"
GENERATE_URL = f"{BASE_URL}/generate"
HISTORY_URL = f"{BASE_URL}/history"

# ========== 界面设置 ==========
st.set_page_config(page_title="差评回复神器 Pro", page_icon="🤖")
st.title("🤖 亚马逊差评回复神器 Pro")
st.caption("前后端分离版 · 专业跨境客服")

# ========== 侧边栏：激活与历史 ==========

TEMPLATE_URL = f"{BASE_URL}/templates"

with st.sidebar:

    st.header("🔐 激活状态")

    if "activated" not in st.session_state:
        st.session_state.activated = False

    if not st.session_state.activated:
        license_input = st.text_input("输入激活码", type="password")
        st.session_state.license_key = license_input  # license_input 是文本框输入的字符串
        if st.button("激活"):
            if license_input:
                try:
                    resp = requests.post(
                        f"{BASE_URL}/activate",
                        json={"license_key": license_input}
                    )
                    if resp.status_code == 200:
                        st.session_state.activated = True
                        st.session_state.license_key = license_input
                        st.success("激活成功！")
                        st.rerun()
                    else:
                        detail = resp.json().get("detail", "激活失败")
                        st.error(f"激活失败：{detail}")
                except requests.exceptions.ConnectionError:
                    st.error("无法连接后端服务")
            else:
                st.warning("请输入激活码")

    else:
        st.success("✅ 已激活")
        if st.session_state.get("activated", False):
            st.success(" 已激活")

            # ========== 新增：查询并显示剩余次数 ==========
            license = st.session_state.get("license_key", "")
            try:
                resp = requests.get(
                    f"{BASE_URL}/license/info",
                    params={"license_key": license},
                    timeout=5
                )
                if resp.status_code == 200:
                    info = resp.json()
                    remaining = info['remaining']
                    total = info['max_uses']
                    used = info['used_count']

                    # 用进度条展示使用情况
                    st.progress(used / total if total > 0 else 1.0,
                                text=f"剩余生成次数：{remaining} / {total}")

                    if remaining == 0:
                        st.warning(" 次数已用完，请联系管理员获取新的激活码")
                    elif remaining <= 3:
                        st.info(f" 仅剩 {remaining} 次，请合理使用")
                else:
                    st.warning("无法获取次数信息")
            except Exception as e:
                st.error(f"查询次数失败：{e}")

        st.write(f"当前激活码：{st.session_state.license_key}")
        if st.button(" 刷新次数"):
            st.rerun()

    st.divider()

    # 新增历史记录
    with st.expander("📋 我的历史记录"):
        if st.session_state.get("activated", False):
            license = st.session_state.get("license_key", "")
            try:
                hist_resp = requests.get(HISTORY_URL, params={"license_key": license})
                if hist_resp.status_code == 200:
                    history = hist_resp.json().get("history", [])
                    if not history:
                        st.caption("暂无记录")
                    else:
                        for item in history[:10]:
                            with st.expander(f"🕒 {item['created_at']} - {item['review'][:20]}..."):
                                st.caption(f"**产品**：{item['product']} | **语言**：{item['language']}")
                                st.text_area("回复", item['reply'], height=100, key=f"h_{item['id']}")
                                # 在历史记录展开后，加一个下载按钮
                                st.markdown(f"[ 下载PDF报告]({BASE_URL}/export/pdf/{item['id']}?license_key={license})",
                                            unsafe_allow_html=True)
                else:
                    st.warning("无法加载历史")
            except:
                st.error("连接后端失败")
        else:
            st.caption("激活后可查看")

# ========== 主界面输入区 ==========
# 获取已激活用户的产品库列表
product_names = []
if st.session_state.get("activated", False):
    license = st.session_state.get("license_key", "")
    try:
        p_resp = requests.get(f"{BASE_URL}/products", params={"license_key": license})
        if p_resp.status_code == 200:
            product_names = [p['product_name'] for p in p_resp.json().get("products", [])]
    except:
        pass

col1, col2 = st.columns(2)
with col1:
    # 如果产品库有内容，显示下拉选择；否则直接显示输入框
    if product_names:
        # 选项：手动输入 + 已有产品名
        options = ["（手动输入）"] + product_names
        selected = st.selectbox(" 选择产品", options)
        if selected == "（手动输入）":
            product = st.text_input("输入新产品名", placeholder="例如：瑜伽垫")
        else:
            product = st.text_input("产品名", value=selected)
    else:
        product = st.text_input(" 产品名称", placeholder="例如：瑜伽垫")
with col2:
    language = st.selectbox(" 目标站点", ["英语", "日语", "德语", "法语", "西班牙语", "意大利语", "葡萄牙语", "韩语"])


review = st.text_area("📝 差评内容", height=150, placeholder="粘贴客户的负面评价...")

# ========== 生成按钮与结果展示 ==========
if st.button("✨ 一键生成回复", type="primary"):
    if not review or not product:
        st.warning("请填写产品名称和差评内容")
    else:
        with st.spinner("AI 正在撰写..."):
            payload = {
                "review": review,
                "product": product,
                "language": language,
                "license_key": st.session_state.get("license_key", "")
            }
            try:
                resp = requests.post(GENERATE_URL, json=payload, timeout=30)
                data = resp.json()
                if data.get("status") == "success":
                    st.success("✅ 回复已生成！")
                    reply = data["reply"]

                    # 显示回复与一键复制
                    safe_reply = html.escape(reply)
                    copy_html = f"""
                    <div style="background-color:#f8f9fa;padding:20px;border-radius:10px;border:1px solid #e0e0e0;">
                        <div style="white-space:pre-wrap;font-family:sans-serif;font-size:15px;line-height:1.6;margin-bottom:15px;">
                            {safe_reply}
                        </div>
                        <button id="copyButton" style="background-color:#ff4b4b;border:none;color:white;padding:10px 24px;border-radius:6px;font-weight:bold;cursor:pointer;">
                            📋 一键复制回复
                        </button>
                    </div>
                    <script>
                        var btn = document.getElementById('copyButton');
                        btn.onclick = function() {{
                            var text = this.parentElement.querySelector('div').innerText;
                            navigator.clipboard.writeText(text).then(function() {{
                                btn.innerHTML = '✅ 已复制！';
                                btn.style.backgroundColor = '#4CAF50';
                                setTimeout(function() {{
                                    btn.innerHTML = '📋 一键复制回复';
                                    btn.style.backgroundColor = '#ff4b4b';
                                }}, 2000);
                            }});
                        }};
                    </script>
                    """
                    st.components.v1.html(copy_html, height=None, scrolling=True)
                    # 在展示回复和分析之后，增加模板保存区
                    # template_name = st.text_input(" 模板名称（用于识别，如：日本站敬语）")
                    # if st.button(" 保存为我的模板"):
                    #     if template_name:
                    #         save_payload = {
                    #             "license_key": st.session_state.get("license_key"),
                    #             "name": template_name,
                    #             "content": reply
                    #         }
                    #         resp = requests.post(TEMPLATE_URL, json=save_payload)
                    #         if resp.status_code == 200:
                    #             st.success("模板已保存！")
                    #         else:
                    #             st.error("保存失败")
                    #     else:
                    #         st.warning("请填写模板名称")

                    # 新增：显示差评分析
                    if "analysis" in data:
                        st.markdown("---")
                        st.subheader("🔍 差评分析（改进建议）")
                        st.info(data["analysis"])

                else:
                    st.error(f"生成失败：{data.get('detail', '未知错误')}")
            except requests.exceptions.ConnectionError:
                st.error("❌ 无法连接后端服务，请确保 backend.py 已启动（端口8000）")
            except Exception as e:
                st.error(f"发生错误：{e}")

st.markdown("---")
st.caption("©你的AI工具 | 亚马逊差评回复神器 Pro")
