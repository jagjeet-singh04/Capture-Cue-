
import json
from datetime import datetime
from pathlib import Path
from config import Config

class HistoryManager:
    """Manages question and answer history"""
    
    def __init__(self):
        self.history = []
        self.history_file = Path(Config.HISTORY_FILE)
        self.load_history()
    
    def add_entry(self, question_image_path, response, timestamp=None):
        """
        Add a new entry to history
        Args:
            question_image_path: Path to the captured image
            response: AI response text
            timestamp: Optional timestamp (uses current time if None)
        """
        if timestamp is None:
            timestamp = datetime.now().isoformat()
        
        entry = {
            'timestamp': timestamp,
            'image_path': question_image_path,
            'response': response,
            'preview': response[:100] + '...' if len(response) > 100 else response
        }
        
        self.history.insert(0, entry)  # Add to beginning
        
        # Keep only last N entries
        if len(self.history) > Config.HISTORY_LIMIT:
            self.history = self.history[:Config.HISTORY_LIMIT]
        
        self.save_history()
    
    def get_history(self, limit=None):
        """
        Get history entries
        Args:
            limit: Maximum number of entries to return (None for all)
        Returns: List of history entries
        """
        if limit:
            return self.history[:limit]
        return self.history
    
    def get_entry(self, index):
        """Get a specific history entry by index"""
        if 0 <= index < len(self.history):
            return self.history[index]
        return None
    
    def clear_history(self):
        """Clear all history"""
        self.history = []
        self.save_history()
    
    def save_history(self):
        """Save history to file"""
        try:
            with open(self.history_file, 'w', encoding='utf-8') as f:
                json.dump(self.history, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving history: {e}")
    
    def load_history(self):
        """Load history from file"""
        try:
            if self.history_file.exists():
                with open(self.history_file, 'r', encoding='utf-8') as f:
                    self.history = json.load(f)
        except Exception as e:
            print(f"Error loading history: {e}")
            self.history = []
    
    def export_history(self, export_path):
        """Export history to a different file"""
        try:
            with open(export_path, 'w', encoding='utf-8') as f:
                json.dump(self.history, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print(f"Error exporting history: {e}")
            return False
