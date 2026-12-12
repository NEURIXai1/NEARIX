import json
import os
import subprocess
import pyautogui
from playwright.sync_api import sync_playwright
from google import genai
from google.genai import types

client = genai.Client()

BLOCKED_COMMANDS = ["rm -rf /", "mkfs", "dd if=", ":(){", "shutdown", "reboot"]

def run_shell(command: str) -> str:
    if any(b in command.lower() for b in BLOCKED_COMMANDS):
        return f"차단됨: 위험 명령({command})"
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=90)
        out = res.stdout.strip()
        err = res.stderr.strip()
        return out if res.returncode == 0 else f"EXIT={res.returncode}\n{err or out}"
    except Exception as e:
        return f"실행 오류: {e}"

def run_visual_browser(goal: str, start_url: str, max_steps: int = 15) -> str:
    cookies_raw = os.environ.get("SESSION_COOKIES_JSON", "").strip()
    history = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--window-size=1280,800"],
        )
        context = browser.new_context(viewport={"width": 1280, "height": 800})

        if cookies_raw:
            try:
                cookies = json.loads(cookies_raw)
                context.add_cookies(cookies)
            except Exception as e:
                history.append(f"쿠키 로드 실패: {e}")

        page = context.new_page()
        page.goto(start_url, wait_until="domcontentloaded", timeout=30000)

        for step in range(1, max_steps + 1):
            page.wait_for_timeout(2000)
            img = page.screenshot(type="png")

            prompt = (
                f"당신은 가상 컴퓨터를 직접 조작하는 AI 에이전트 NEARIx입니다.\n"
                f"목표: {goal}\n"
                f"최근 기록: {history[-5:]}\n"
                "화면 해상도는 1280x800입니다. 목표 달성을 위한 다음 행동 1가지를 JSON으로만 출력하세요.\n"
                "액션 형식:\n"
                '- {"action": "click", "x": 640, "y": 400, "reason": "버튼 클릭"}\n'
                '- {"action": "type", "x": 640, "y": 400, "text": "입력내용", "press_enter": true, "reason": "검색어 입력"}\n'
                '- {"action": "scroll", "dy": 500, "reason": "아래로 스크롤"}\n'
                '- {"action": "goto", "url": "https://...", "reason": "URL 이동"}\n'
                '- {"action": "done", "summary": "결과 요약", "reason": "완료 또는 결제 직전 도달"}\n'
                "규칙: 실제 결제 승인, 카드번호/비밀번호 입력 직전에는 반드시 action을 'done'으로 멈추세요."
            )

            res = client.models.generate_content(
                model="gemini-2.5-flash-lite",
                contents=[types.Part.from_bytes(data=img, mime_type="image/png"), prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1),
            )
            cmd = json.loads(res.text)
            history.append(cmd)
            print(f"[Visual Step {step}] {cmd}")

            act = cmd.get("action")
            if act == "done":
                page.screenshot(path="final_screen.png")
                browser.close()
                return cmd.get("summary", "시각 작업 완료")
            elif act == "click":
                page.mouse.click(int(cmd["x"]), int(cmd["y"]))
            elif act == "type":
                page.mouse.click(int(cmd["x"]), int(cmd["y"]))
                page.keyboard.type(cmd["text"], delay=40)
                if cmd.get("press_enter"):
                    page.keyboard.press("Enter")
            elif act == "scroll":
                page.mouse.wheel(0, int(cmd.get("dy", 500)))
            elif act == "goto":
                page.goto(cmd["url"], wait_until="domcontentloaded")

        page.screenshot(path="final_screen.png")
        browser.close()
        return "최대 단계 도달 (final_screen.png 확인)"

def desktop_click(x: int, y: int) -> str:
    pyautogui.click(x, y)
    return f"데스크톱 좌표 ({x}, {y}) 클릭 완료"

def desktop_type(text: str) -> str:
    pyautogui.write(text, interval=0.03)
    return f"텍스트 입력 완료: {text}"

def main():
    user_prompt = os.environ.get("USER_PROMPT", "").strip()
    if not user_prompt:
        raise SystemExit("USER_PROMPT가 비어 있습니다.")

    config = types.GenerateContentConfig(
        system_instruction=(
            "당신의 이름은 NEARIx이며, 가상 우분투 컴퓨터(셸 + 가상 모니터 크롬 브라우저)를 제어하는 자율 비서입니다. "
            "웹사이트 탐색, 상품 검색, 장바구니 담기 등 화면 조작이 필요하면 run_visual_browser를 호출하고, "
            "파일 생성, 코드 실행, 데이터 정리가 필요하면 run_shell을 호출하세요. "
            "작업이 끝나면 수행 내역과 결과를 명확하게 정리해 보고하세요."
        ),
        tools=[run_shell, run_visual_browser, desktop_click, desktop_type],
        temperature=0.2,
    )

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=user_prompt,
        config=config,
    )

    output = response.text or "(완료)"
    print(output)
    with open("result.md", "w", encoding="utf-8") as f:
        f.write(output)

if __name__ == "__main__":
    main()
