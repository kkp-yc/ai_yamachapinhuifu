import requests
import sys

BASE_URL = "http://localhost:8501"  # 替换为你的后端地址
AUTH = ("admin", "admin123")  # 替换为真实管理员密码


def generate_keys(num=1, max_uses=50, prefix="PROMO"):
    resp = requests.post(f"{BASE_URL}/admin/generate_keys",
                         json={"num_keys": num, "max_uses": max_uses, "prefix": prefix},
                         auth=AUTH)
    if resp.status_code == 200:
        data = resp.json()
        print(f"生成成功，验证码列表：")
        for k in data["generated_keys"]:
            print(f"  {k['key']} (可用 {k['max_uses']} 次)")
    else:
        print(f"生成失败：{resp.text}")


def list_keys():
    resp = requests.get(f"{BASE_URL}/admin/list_keys", auth=AUTH)
    if resp.status_code == 200:
        keys = resp.json()["keys"]
        if not keys:
            print("暂无验证码")
            return
        print(f"{'ID':<5} {'验证码':<25} {'已用/总数':<12} {'状态':<10}")
        print("-" * 60)
        for k in keys:
            status = "有效" if k["is_active"] else "停用"
            print(f"{k['id']:<5} {k['key']:<25} {k['used_count']}/{k['max_uses']:<12} {status}")
    else:
        print(f"查询失败：{resp.text}")


def toggle_key(key_id):
    """启用/停用指定验证码"""
    resp = requests.put(f"{BASE_URL}/admin/toggle_key/{key_id}", auth=AUTH)
    if resp.status_code == 200:
        print(resp.json()["message"])
    else:
        print(f"操作失败：{resp.text}")


def increase_uses(key_id, additional):
    """追加使用次数"""
    resp = requests.put(f"{BASE_URL}/admin/increase_uses/{key_id}",
                        json={"additional": additional}, auth=AUTH)
    if resp.status_code == 200:
        print(resp.json()["message"])
    else:
        print(f"操作失败：{resp.text}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法：")
        print("  python admin_cli.py list")
        print("  python admin_cli.py generate [数量] [次数] [前缀]")
        print("  python admin_cli.py toggle [验证码ID]")
        print("  python admin_cli.py increase [验证码ID] [追加次数]")
        sys.exit(0)

    cmd = sys.argv[1]
    if cmd == "list":
        list_keys()
    elif cmd == "generate":
        num = int(sys.argv[2]) if len(sys.argv) > 2 else 1
        uses = int(sys.argv[3]) if len(sys.argv) > 3 else 50
        prefix = sys.argv[4] if len(sys.argv) > 4 else "PROMO"
        generate_keys(num, uses, prefix)
    elif cmd == "toggle":
        if len(sys.argv) < 3:
            print("请提供验证码ID，例如：python admin_cli.py toggle 1")
        else:
            toggle_key(int(sys.argv[2]))
    elif cmd == "increase":
        if len(sys.argv) < 4:
            print("请提供验证码ID和追加次数，例如：python admin_cli.py increase 1 20")
        else:
            increase_uses(int(sys.argv[2]), int(sys.argv[3]))
    else:
        print("未知命令")
