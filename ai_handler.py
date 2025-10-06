import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold
from config import Config

class AIHandler:
    """Handles interactions with Google's Gemini AI"""
    
    def __init__(self):
        """Initialize Gemini AI client"""
        try:
            genai.configure(api_key=Config.GEMINI_API_KEY)
            self.model = genai.GenerativeModel(Config.GEMINI_MODEL)
            self.chat_history = []
        except Exception as e:
            print(f"Error initializing AI handler: {e}")
            raise

    def analyze_image(self, image_bytes, custom_prompt=None):
        """
        Send image to Gemini AI for analysis
        Args:
            image_bytes: Image data in bytes
            custom_prompt: Optional custom prompt (uses default if None)
        Returns: AI response text
        """
        if image_bytes is None:
            return "Error: No image data provided"
        
        try:
            # Prepare the prompt
            prompt = custom_prompt if custom_prompt else Config.DEFAULT_PROMPT
            
            # Create image part
            image_part = {
                'mime_type': 'image/png',
                'data': image_bytes
            }
            
            # Generate content with safety settings
            safety_settings = {
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
            }
            
            # Send request to Gemini
            response = self.model.generate_content(
                [prompt, image_part],
                safety_settings=safety_settings
            )
            
            # Extract and return the response
            if response and response.text:
                return response.text
            else:
                return "No response generated. The image might be unclear or the question might be blocked by safety filters."
        
        except Exception as e:
            error_msg = f"Error analyzing image: {str(e)}"
            print(error_msg)
            return error_msg

    def get_detailed_explanation(self, previous_response, question):
        """
        Get more detailed explanation for a previous answer
        Args:
            previous_response: The previous AI response
            question: User's follow-up question
        Returns: Detailed explanation
        """
        try:
            prompt = f"""Previous answer: {previous_response}

Follow-up question: {question}

Please provide a more detailed explanation addressing the follow-up question."""
            
            response = self.model.generate_content(prompt)
            return response.text if response and response.text else "Unable to generate detailed explanation."
        
        except Exception as e:
            return f"Error getting detailed explanation: {str(e)}"
