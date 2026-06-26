# IBN-LLM: Intent-Based Networking via Large Language Models

An LLM-driven framework that translates plain English network configuration requests into SDN controller flow rules, with a focus on conflict detection. Targeting IEEE INFOCOM 2027.

## Setup (WSL2 / Linux)

```bash
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git mininet
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # fill in API keys
```

## Verify Environment

```bash
# SDN controller
python src/verify_ryu.py

# LLM API
python src/verify_llm_access.py

# Mininet (requires sudo)
sudo mn --test pingall
```
