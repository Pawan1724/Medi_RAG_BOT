import base64
import requests
import io
from PIL import Image
import logging
from dotenv import load_dotenv
import os

# Load .env variables
load_dotenv()
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_API_KEY = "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"

if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is not set in the .env file")

def analyze_image(image_file, query):
    try:
        image_content = image_file.read()
        if not image_content:
            return {"error": "Empty file"}

        # Validate image
        try:
            img = Image.open(io.BytesIO(image_content))
            img.verify()
        except Exception as e:
            logger.error(f"Invalid image format: {str(e)}")
            return {"error": f"Invalid image format: {str(e)}"}

        # Encode image to base64
        encoded_image = base64.b64encode(image_content).decode("utf-8")

        # Format messages
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": query},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded_image}"}}
                ]
            }
        ]

        def make_api_request(model):
            response = requests.post(
                GROQ_API_URL,
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": 1000
                },
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json"
                },
                timeout=30
            )

            # 🔍 Check if it's JSON
            content_type = response.headers.get('Content-Type', '')
            if 'application/json' not in content_type:
                logger.error(f"Non-JSON response from {model}: {response.text[:200]}")
                return {
                    "status": response.status_code,
                    "error": "Invalid response format",
                    "details": response.text[:200]
                }

            return response

        # Make requests
        llama_response = make_api_request("meta-llama/llama-4-maverick-17b-128e-instruct")
        llava_response = make_api_request("meta-llama/llama-4-scout-17b-16e-instruct")

        # Collect responses
        responses = {}
        for model, response in [("llama", llama_response), ("llava", llava_response)]:
            if isinstance(response, dict) and response.get("error"):
                responses[model] = f"Error: {response['error']} - {response.get('details', '')}"
            elif response.status_code == 200:
                result = response.json()
                answer = result["choices"][0]["message"]["content"]
                responses[model] = answer
            else:
                responses[model] = f"Error: {response.status_code} - {response.text[:200]}"

        return responses

    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        return {"error": f"Unexpected error: {str(e)}"}
