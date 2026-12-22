import os
import subprocess

# agy는 실행 중에 자기 자신을 업데이트한다. Tiebreak이 중지하며 강제로 끝낼 때 겹치면 설치본이 깨질 수 있어 끈다
os.environ["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # 앱 창에서 CLI를 켤 때 검은 콘솔 창이 뜨지 않게
