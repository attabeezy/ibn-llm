import os
import anthropic
from dotenv import load_dotenv

load_dotenv()

key = os.environ.get("ANTHROPIC_API_KEY")
if not key:
    raise SystemExit("ANTHROPIC_API_KEY not set in .env")

client = anthropic.Anthropic(api_key=key)
msg = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=64,
    messages=[{"role": "user", "content": "Reply with exactly: IBN-LLM ready"}],
)
print(msg.content[0].text)
