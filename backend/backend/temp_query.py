from PIL import Image
from openai import OpenAI 
from dotenv import load_dotenv
import time
import io
import base64


start_time = time.time()
load_dotenv()
client = OpenAI()

def encode_image(pil_image):
    """
    Encode a PIL image to a base64 string.
    """
    buffered = io.BytesIO()
    pil_image.save(buffered, format="PNG")
    return base64.b64encode(buffered.getvalue()).decode('utf-8')

def generate_markdown(pil_image):

    base64_image = encode_image(pil_image)
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            "text":  "Output the text in the provided image in a markdown(.md) format. Donot output anything else. Donot output anything if there is no text in the image."
            },
            {
            "type": "image_url",
            "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
            },
            },
        ],
        },
        ]
    
    response = client.chat.completions.create(
        model="gpt-5-mini",
        messages=messages
    )

    return (response.choices[0].message.content).replace("```markdown","").replace("```","")


image = Image.open("C:\\Users\\Public\\ocr\\server\\backend\\media\\sections\\67cad2d3c07c18507671d64b.png")

print(generate_markdown(image))
end_time = time.time()

print(f"\n⏱️ Time taken: {end_time - start_time:.2f} seconds")
