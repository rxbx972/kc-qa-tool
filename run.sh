#!/bin/bash
# KC 파싱 품질 검증 도구 팀 서버: ./run.sh  →  http://<이 Mac IP>:8000 (같은 네트워크)
set -e
cd "$(dirname "$0")"
if [ ! -f .env ]; then cp .env.example .env; echo ".env를 만들었습니다. KC_API_KEY를 입력한 뒤 다시 실행하세요."; exit 1; fi
# 로그인 쿠키 서명 키: 없으면 한 번 만들어 .env에 넣는다(값은 화면에 출력하지 않음)
if ! grep -q '^SESSION_SECRET=.' .env; then
  printf '\nSESSION_SECRET=%s\n' "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" >> .env
  echo ".env에 SESSION_SECRET을 만들었습니다."
fi
if [ ! -d .venv ]; then python3 -m venv .venv; fi
.venv/bin/pip install -q -r requirements.txt
if [ ! -s users.json ] || [ "$(.venv/bin/python -m kcqa.users list | wc -l | tr -d ' ')" = "0" ]; then
  echo "계정이 없습니다. 먼저 계정을 만드세요:  .venv/bin/python -m kcqa.users add <아이디>"
  exit 1
fi
IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<IP 확인 실패: 시스템 설정 > 네트워크에서 확인>")
echo "-------------------------------------------------------------"
echo " 팀원 접속 주소: http://$IP:8000"
echo " 이 Mac에서:     http://localhost:8000"
echo " 서버가 도는 동안 잠자기를 막습니다(caffeinate). 끄려면 Ctrl+C"
echo "-------------------------------------------------------------"
exec caffeinate -i .venv/bin/uvicorn kcqa.app:app --host 0.0.0.0 --port 8000
