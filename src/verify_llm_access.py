import os
import openai
from dotenv import load_dotenv

load_dotenv()

key = os.environ.get("OPENROUTER_API_KEY")
if not key:
    raise SystemExit("OPENROUTER_API_KEY not set in .env")

client = openai.OpenAI(api_key=key, base_url="https://openrouter.ai/api/v1")
response = client.chat.completions.create(
    model="anthropic/claude-haiku-4.5",
    max_tokens=64,
    messages=[{"role": "user", "content": "Reply with exactly: IBN-LLM ready"}],
)
print(response.choices[0].message.content)
