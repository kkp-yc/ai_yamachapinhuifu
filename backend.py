import os
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from openai import OpenAI  # ← 这一行必须有！
from dotenv import load_dotenv
from database import get_connection, init_db
from database import init_db
from collections import defaultdict
import time
import hashlib
import requests
import json
from fastapi import Query
from fastapi import Body
# from fpdf import FPDF
from fastapi.responses import Response
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit
from fastapi.responses import Response
import io
from fastapi import Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import secrets
from fastapi import Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import secrets
import random
import string


# -------------------- 配置区 --------------------
# 使用环境变量存储敏感信息（部署时再设置，本地测试可先硬编码）

# 加载 .env 文件中的环境变量
load_dotenv()

# 从环境变量读取，不再硬编码
API_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("OPENAI_BASE_URL")

def check_license_active(key):
    """只检查激活码是否存在且处于有效状态，不检查剩余次数"""
    if not key:
        return False
    conn = get_connection()
    row = conn.execute(
        "SELECT is_active FROM license_keys WHERE key=?",
        (key,)
    ).fetchone()
    conn.close()
    return row is not None and row['is_active'] == 1

def check_license_exists(key):
    """只检查激活码是否有效，不消耗次数（用于历史、产品等查询）"""
    conn = get_connection()
    row = conn.execute(
        "SELECT is_active FROM license_keys WHERE key=? AND used_count < max_uses",
        (key,)
    ).fetchone()
    conn.close()
    return row is not None

def check_and_use_license(key):
    """检查并消耗一次（用于生成回复）"""
    conn = get_connection()
    row = conn.execute(
        "SELECT max_uses, used_count, is_active FROM license_keys WHERE key=?",
        (key,)
    ).fetchone()
    if not row:
        conn.close()
        return False
    max_uses, used, active = row
    if not active or used >= max_uses:
        conn.close()
        return False
    conn.execute("UPDATE license_keys SET used_count = used_count + 1 WHERE key=?", (key,))
    conn.commit()
    conn.close()
    return True

# 初始化 OpenAI 客户端
client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
init_db()
app = FastAPI(title="亚马逊差评回复系统 API")

from fastapi import Body

# 验证码验证接口
@app.post("/activate")
def activate_license(license_key: str = Body(..., embed=True)):
    """验证激活码有效性，不消耗次数（激活不消耗）"""
    conn = get_connection()
    row = conn.execute(
        "SELECT max_uses, used_count, is_active FROM license_keys WHERE key=?",
        (license_key,)
    ).fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=403, detail="无效的激活码")

    max_uses, used, active = row
    if not active or used >= max_uses:
        raise HTTPException(status_code=403, detail="激活码已失效或次数已用完")

    # 不再执行 UPDATE 消耗次数
    return {"status": "success", "message": "激活验证通过", "license_key": license_key}


# ========== 管理员认证 ==========
security = HTTPBasic()


def verify_admin(credentials: HTTPBasicCredentials = Depends(security)):
    correct_username = "admin"
    correct_password = os.getenv("ADMIN_PASSWORD", "admin123")

    is_user_ok = secrets.compare_digest(credentials.username, correct_username)
    is_pass_ok = secrets.compare_digest(credentials.password, correct_password)

    if not (is_user_ok and is_pass_ok):
        raise HTTPException(
            status_code=401,
            detail="管理员认证失败",
            headers={"WWW-Authenticate": "Basic"}
        )
    return credentials.username


# -------------------- 数据模型 --------------------
class ReviewRequest(BaseModel):
    review: str
    product: str
    language: str = "英语"
    license_key: str = None  # 许可证密钥，暂时不用


# -------------------- 核心接口 --------------------
# -------------------- 模拟有效激活码列表 --------------------
# VALID_LICENSES = {"FREE-TEST-123", "PRO-MEMBER-456"}
#管理员认证中间间

@app.get("/products")
def get_products(license_key: str = Query(...)):
    if not check_license_active(license_key):
        raise HTTPException(status_code=403, detail="无效的激活码")

    conn = get_connection()
    rows = conn.execute(
        "SELECT id, product_name, notes FROM products WHERE license_key=? ORDER BY created_at DESC",
        (license_key,)
    ).fetchall()
    conn.close()
    return {"status": "success", "products": [dict(r) for r in rows]}


@app.post("/products")
def add_product(license_key: str = Body(...), product_name: str = Body(...), notes: str = Body("")):
    if not check_license_active(license_key):
        raise HTTPException(status_code=403, detail="无效的激活码")

    conn = get_connection()
    conn.execute(
        "INSERT INTO products (license_key, product_name, notes) VALUES (?, ?, ?)",
        (license_key, product_name, notes)
    )
    conn.commit()
    conn.close()
    return {"status": "success", "message": "产品已添加"}


@app.delete("/products/{product_id}")
def delete_product(product_id: int, license_key: str = Query(...)):
    if license_key not in VALID_LICENSES:
        raise HTTPException(status_code=403, detail="无效许可证")
    conn = get_connection()
    conn.execute("DELETE FROM products WHERE id=? AND license_key=?", (product_id, license_key))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "产品已删除"}


@app.get("/templates")
def get_templates(license_key: str = Query(...)):
    if not check_license_active(license_key):
        raise HTTPException(status_code=403, detail="无效的激活码")

    conn = get_connection()
    rows = conn.execute(
        "SELECT id, name, content, created_at FROM templates WHERE license_key=? ORDER BY created_at DESC",
        (license_key,)
    ).fetchall()
    conn.close()
    return {"status": "success", "templates": [dict(r) for r in rows]}


@app.post("/templates")
def add_template(license_key: str = Body(...), name: str = Body(...), content: str = Body(...)):
    if not check_license_active(license_key):
        raise HTTPException(status_code=403, detail="无效的激活码")
    conn = get_connection()
    conn.execute(
        "INSERT INTO templates (license_key, name, content) VALUES (?, ?, ?)",
        (license_key, name, content)
    )
    conn.commit()
    conn.close()
    return {"status": "success", "message": "模板已保存"}


@app.delete("/templates/{template_id}")
def delete_template(template_id: int, license_key: str = Query(...)):
    if license_key not in VALID_LICENSES:
        raise HTTPException(status_code=403, detail="无效许可证")
    conn = get_connection()
    conn.execute("DELETE FROM templates WHERE id=? AND license_key=?", (template_id, license_key))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "模板已删除"}


@app.get("/history")
def get_history(license_key: str = Query(..., description="用户的激活码")):
    # 简单验证激活码合法性（确保是已知激活码）
    if not check_license_active(license_key):
        raise HTTPException(status_code=403, detail="无效的激活码")
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, product, language, review, reply, created_at FROM history WHERE license_key=? ORDER BY created_at DESC LIMIT 20",
        (license_key,)
    ).fetchall()
    conn.close()
    # 转换为字典列表
    history_list = [dict(row) for row in rows]
    return {"status": "success", "history": history_list}

# ========== 管理员接口 ==========
@app.post("/admin/generate_keys")
def generate_keys(
    _: str = Depends(verify_admin),
    num_keys: int = Body(..., embed=True),
    max_uses: int = Body(..., embed=True),
    prefix: str = Body("PROMO", embed=True)
):
    conn = get_connection()
    new_keys = []
    for i in range(num_keys):
        random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        key = f"{prefix}-{random_part}"
        try:
            conn.execute(
                "INSERT INTO license_keys (key, max_uses) VALUES (?, ?)",
                (key, max_uses)
            )
            new_keys.append({"key": key, "max_uses": max_uses})
        except sqlite3.IntegrityError:
            continue
    conn.commit()
    conn.close()
    return {"status": "success", "generated_keys": new_keys}

@app.get("/admin/list_keys")
def list_keys(_: str = Depends(verify_admin)):
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, key, max_uses, used_count, is_active, created_at FROM license_keys ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return {"keys": [dict(r) for r in rows]}



@app.post("/generate")
async def generate_reply(request: ReviewRequest):
    # 验证许可证
    if not request.license_key or not check_and_use_license(request.license_key):
        raise HTTPException(status_code=403, detail="无效或已用完的许可证密钥")

    # ... 后面生成逻辑保持不变 ...

    # 1. 可选：许可证验证（后续集成支付时开启）
    # if request.license_key != "TEST-123":
    #     raise HTTPException(status_code=403, detail="无效许可证")

    # 2. 语言映射
    languages_map = {
        "英语": "English",
        "日语": "日本語",
        "德语": "Deutsch",
        "法语": "Français",
        "西班牙语": "Español",
        "意大利语": "Italiano",
        "葡萄牙语": "Português",
        "韩语": "한국어"
    }
    target_lang = languages_map.get(request.language, "English")

    # 3. 构建提示词（这就是我们之前打磨好的核心）
    prompt = f"""
你是一名在亚马逊工作12年的顶级客服专家，精通{target_lang}。
你的任务是用{target_lang}回复一个差评，目标是最大限度地挽回客户并让潜在买家看完后更信任我们的品牌。

回复必须严格遵循这个结构：
1. 共情：真诚感谢客户反馈，表达理解
2. 解决：清晰说明解决方案（全程不推卸责任）
3. 强调：自然地带出产品核心优势1-2个
4. 行动：引导客户通过站内信联系以便对接售后

语言风格要求：
- 用词地道、自然、口语化，绝对不要翻译腔
- 带1-2个合适的Emoji（但不要太多）
- 回复长度控制在100词左右，适合手机阅读
- 如果是日本站，务必使用敬语；如果是德国站，语气要专业且直接

请直接生成2种不同风格的{target_lang}回复：

差评内容：
{request.review}

产品名称：
{request.product}
"""
    # 4. 调用 OpenAI
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}]
        )
        reply_text = response.choices[0].message.content
        # 分析差评
        analysis_prompt = f"""
        你是一名资深的亚马逊产品经理。请分析以下差评，指出产品最可能存在的问题，并给出具体的改进建议。
        用中文回答，格式：
        【核心问题】
        （1-2句话）
        【改进建议】
        1. ...
        2. ...
        （不超过3条）

        差评内容：
        {request.review}
        产品名称：{request.product}
        """
        analysis_resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": analysis_prompt}]
        )
        analysis_text = analysis_resp.choices[0].message.content

        # 在返回结果前（return 之前）
        from database import get_connection
        conn = get_connection()
        conn.execute(
            "INSERT INTO history (license_key, product, language, review, reply) VALUES (?, ?, ?, ?, ?)",
            (request.license_key, request.product, request.language, request.review, reply_text)
        )
        conn.commit()
        conn.close()
        # 最后返回时将 analysis 加入
        return {"status": "success", "reply": reply_text, "analysis": analysis_text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI生成失败: {str(e)}")


# -------------------- 健康检查 --------------------
@app.get("/")
def root():
    return {"message": "差评回复 API 运行中"}


# 尝试注册中文字体（如果系统有），没有则用内置 Helvetica 显示英文
try:
    # Windows 常见中文字体，如果不存在不会报错，我们只用 fallback
    pdfmetrics.registerFont(TTFont('SimSun', 'simsun.ttc'))
    pdfmetrics.registerFont(TTFont('DejaVu', 'DejaVuSans.ttf'))
except:
    pass


def generate_pdf_content(record):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    # 确定一个可用的字体
    try:
        pdfmetrics.getFont('DejaVu')  # 检查是否注册过
        main_font = 'DejaVu'
        fallback_size = 12
    except:
        main_font = 'Helvetica'
        fallback_size = 12

    c.setFont(main_font, fallback_size)
    y = height - 30 * mm
    left_margin = 20 * mm
    line_height = 5 * mm

    # 标题
    c.drawString(left_margin, y, f"Review Reply Report - {record['product']}")
    y -= line_height * 2

    c.setFont(main_font, 10)
    c.drawString(left_margin, y, f"Date: {record['created_at']}")
    y -= line_height
    c.drawString(left_margin, y, f"Target Site: {record['language']}")
    y -= line_height * 2

    # 差评原文
    c.drawString(left_margin, y, "Original Review:")
    y -= line_height
    for line in simpleSplit(record['review'], main_font, 10, width - 2 * left_margin):
        c.drawString(left_margin, y, line)
        y -= line_height
        if y < 15 * mm:
            c.showPage()
            y = height - 30 * mm

    y -= line_height * 2

    # 推荐回复
    c.drawString(left_margin, y, "Suggested Reply:")
    y -= line_height
    for line in simpleSplit(record['reply'], main_font, 10, width - 2 * left_margin):
        c.drawString(left_margin, y, line)
        y -= line_height
        if y < 15 * mm:
            c.showPage()
            y = height - 30 * mm

    c.save()
    buf.seek(0)
    return buf.read()
# ========== 管理：停用/激活/追加次数 ==========
@app.put("/admin/toggle_key/{key_id}")
def toggle_key_status(key_id: int, _: str = Depends(verify_admin)):
    """翻转激活码的启用/停用状态"""
    conn = get_connection()
    row = conn.execute("SELECT is_active FROM license_keys WHERE id=?", (key_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="验证码不存在")
    new_status = 0 if row['is_active'] == 1 else 1
    conn.execute("UPDATE license_keys SET is_active=? WHERE id=?", (new_status, key_id))
    conn.commit()
    conn.close()
    status_text = "启用" if new_status == 1 else "停用"
    return {"status": "success", "message": f"验证码已{status_text}", "is_active": new_status}

@app.put("/admin/increase_uses/{key_id}")
def increase_uses(key_id: int, additional: int = Body(..., embed=True), _: str = Depends(verify_admin)):
    """为指定验证码增加可用次数"""
    if additional <= 0:
        raise HTTPException(status_code=400, detail="增加次数必须大于0")
    conn = get_connection()
    row = conn.execute("SELECT key, max_uses FROM license_keys WHERE id=?", (key_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="验证码不存在")
    conn.execute("UPDATE license_keys SET max_uses = max_uses + ? WHERE id=?", (additional, key_id))
    conn.commit()
    conn.close()
    return {"status": "success", "message": f"验证码 {row['key']} 次数已增加 {additional}，当前总次数：{row['max_uses'] + additional}"}


@app.get("/license/info")
def get_license_info(license_key: str = Query(...)):
    """查询验证码的剩余次数等信息"""
    conn = get_connection()
    row = conn.execute(
        "SELECT key, max_uses, used_count, is_active FROM license_keys WHERE key=?",
        (license_key,)
    ).fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="验证码不存在")

    return {
        "key": row['key'],
        "max_uses": row['max_uses'],
        "used_count": row['used_count'],
        "remaining": row['max_uses'] - row['used_count'],
        "is_active": bool(row['is_active'])
    }

@app.get("/export/pdf/{history_id}")
def export_pdf(history_id: int, license_key: str = Query(...)):
    if license_key not in VALID_LICENSES:
        raise HTTPException(status_code=403, detail="无效许可证")
    conn = get_connection()
    row = conn.execute(
        "SELECT product, language, review, reply, created_at FROM history WHERE id=? AND license_key=?",
        (history_id, license_key)
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="记录不存在")

    record = dict(row)
    pdf_bytes = generate_pdf_content(record)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=review_reply_{history_id}.pdf"}
    )


# def safe_text(s):
#     return s.encode("latin-1", errors="replace").decode("latin-1")
#
# @app.get("/export/pdf/{history_id}")
# def export_pdf(history_id: int, license_key: str = Query(...)):
#     if license_key not in VALID_LICENSES:
#         raise HTTPException(status_code=403, detail="无效许可证")
#     conn = get_connection()
#     row = conn.execute(
#         "SELECT product, language, review, reply, created_at FROM history WHERE id=? AND license_key=?",
#         (history_id, license_key)
#     ).fetchone()
#     conn.close()
#     if not row:
#         raise HTTPException(status_code=404, detail="记录不存在")
#
#     pdf = FPDF()
#     pdf.add_page()
#     pdf.set_font("Courier", size=12)
#
#     pdf.cell(200, 10, txt=safe_text(f"Review Reply Report - {row['product']}"), ln=1)
#     pdf.set_font("Courier", size=10)
#     pdf.cell(200, 10, txt=safe_text(f"Date: {row['created_at']}"), ln=1)
#     pdf.cell(200, 10, txt=safe_text(f"Target Site: {row['language']}"), ln=1)
#     pdf.ln(5)
#     pdf.cell(0, 8, txt=safe_text("Original Review:"), ln=1)
#     pdf.multi_cell(0, 8, txt=safe_text(row['review']))
#     pdf.ln(3)
#     pdf.cell(0, 8, txt=safe_text("Suggested Reply:"), ln=1)
#     pdf.multi_cell(0, 8, txt=safe_text(row['reply']))
#
#     pdf_bytes = pdf.output()
#     return Response(content=pdf_bytes, media_type="application/pdf",
#                     headers={"Content-Disposition": f"attachment; filename=review_reply_{history_id}.pdf"})


# -------------------- 启动入口 --------------------
if __name__ == "__main__":
    @app.on_event("startup")
    def startup():
        init_db()

    uvicorn.run(app, host="0.0.0.0", port=8080)
