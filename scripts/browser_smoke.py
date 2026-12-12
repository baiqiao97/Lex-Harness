"""用真实 Chromium 验证中文工作台和窄屏显示。"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    root = Path(__file__).resolve().parents[1]
    executable = os.environ.get("LEX_TEST_PYTHON", str(root / ".venv/bin/python"))
    with tempfile.TemporaryDirectory(prefix="lex-chromium-") as folder:
        serve = subprocess.Popen([executable, "-m", "lex_harness", "--data-dir", folder, "serve", "--port", "0"],
                                 cwd=root, stdout=subprocess.PIPE, text=True)
        try:
            url = serve.stdout.readline().strip().split()[-1]
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=os.environ.get("LEX_TEST_CHROMIUM", "/usr/bin/chromium"),
                                                     args=["--no-sandbox"])
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url)
                expect(page.get_by_role("heading", name="法学工作台")).to_be_visible()
                capture = os.environ.get("LEX_SCREENSHOT_DIR")
                if capture:
                    page.screenshot(path=str(Path(capture) / "lex-desktop.png"), full_page=True)
                page.get_by_role("navigation").get_by_text("法律知识库").click()
                page.get_by_role("button", name="载入公开资料示例").click()
                expect(page.get_by_role("status")).to_contain_text("公开来源")
                page.get_by_placeholder("例如：诚信原则、民法典第七条").fill("诚信原则")
                page.get_by_role("button", name="检索", exact=True).click()
                expect(page.get_by_role("heading", name="中华人民共和国民法典 · 第七条")).to_be_visible()
                page.locator("#source-form input[type=file]").set_input_files(
                    {"name": "笔记.md", "mimeType": "text/plain", "buffer": "诚信分析课堂记录".encode()})
                page.locator("#source-form input[name=title]").fill("浏览器导入的笔记")
                page.get_by_role("button", name="导入到本地知识库").click()
                expect(page.get_by_role("heading", name="浏览器导入的笔记", exact=True)).to_be_visible()
                page.get_by_role("navigation").get_by_text("研究项目").click()
                page.get_by_label("名称", exact=True).fill("浏览器研究项目")
                page.get_by_label("研究问题", exact=True).fill("诚信原则与交易安全")
                page.get_by_role("button", name="创建项目").click()
                expect(page.get_by_role("heading", name="浏览器研究项目")).to_be_visible()
                page.get_by_role("link", name="新建研究任务").click()
                page.get_by_label("任务描述", exact=True).fill("研究诚信原则及其相反论证")
                page.get_by_role("button", name="创建并运行").click()
                expect(page.get_by_role("heading", name="独立核验记录")).to_be_visible(timeout=10000)
                expect(page.locator("#task-actions")).to_contain_text("未核验")
                expect(page.get_by_role("link", name="导出 Markdown")).to_be_visible()
                page.get_by_role("navigation").get_by_text("间隔复习").click()
                page.get_by_label("题目", exact=True).fill("诚信原则是什么？")
                page.get_by_label("参考答案", exact=True).fill("专用浏览器参考答案")
                page.get_by_role("button", name="保存卡片").click()
                page.get_by_role("button", name="开始练习").click()
                expect(page.locator("#practice")).not_to_contain_text("专用浏览器参考答案")
                page.get_by_label("独立作答", exact=True).fill("作答")
                page.get_by_role("button", name="提交并显示参考答案").click()
                expect(page.locator("#practice")).to_contain_text("专用浏览器参考答案")
                page.get_by_label("对照后的掌握程度", exact=True).select_option("good")
                page.get_by_label("反馈或错因", exact=True).fill("需回看条号")
                page.get_by_role("button", name="保存复习反馈").click()
                expect(page.locator("#practice")).to_contain_text("练习已记录")
                page.get_by_role("navigation").get_by_text("设置").click()
                expect(page.get_by_role("heading", name="模型与 API")).to_be_visible()
                for width in (390, 768):
                    page.set_viewport_size({"width": width, "height": 840})
                    page.goto(url + "#home")
                    expect(page.get_by_role("heading", name="法学工作台")).to_be_visible()
                    horizontal = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                    if horizontal:
                        raise AssertionError(f"页面在 {width}px 横向溢出")
                    if capture and width == 390:
                        page.screenshot(path=str(Path(capture) / "lex-mobile.png"), full_page=True)
                if errors:
                    raise AssertionError(errors)
                browser.close()
            print(json.dumps({"browser": "Chromium", "widths": [1440, 768, 390],
                              "flows": ["library", "local import", "research", "task audit", "practice", "settings"],
                              "page_errors": errors}))
        finally:
            serve.terminate()
            serve.wait(timeout=10)


if __name__ == "__main__":
    main()
