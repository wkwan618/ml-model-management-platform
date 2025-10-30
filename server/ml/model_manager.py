import torch
import os
import logging
from typing import Optional, Dict, Any
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

class ModelManager:
    """Manages PyTorch model loading, caching, and inference"""
    
    def __init__(self, models_dir: str = "uploads"):
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(exist_ok=True)
        self.loaded_models: Dict[str, torch.nn.Module] = {}
        self.model_metadata: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        
    def load_model(self, model_path: str, model_id: str) -> bool:
        """Load a PyTorch model from file"""
        try:
            with self._lock:
                # Check if model is already loaded
                if model_id in self.loaded_models:
                    logger.info(f"Model {model_id} already loaded")
                    return True
                
                # Load the model
                device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
                model = torch.load(model_path, map_location=device, weights_only=False)
                
                # Set model to evaluation mode
                if hasattr(model, 'eval'):
                    model.eval()
                
                # Store the loaded model
                self.loaded_models[model_id] = model
                
                # Extract and store metadata
                metadata = self._extract_model_metadata(model, model_path)
                self.model_metadata[model_id] = metadata
                
                logger.info(f"Successfully loaded model {model_id}")
                return True
                
        except Exception as e:
            logger.error(f"Failed to load model {model_id}: {str(e)}")
            return False
    
    def unload_model(self, model_id: str) -> bool:
        """Unload a model from memory"""
        try:
            with self._lock:
                if model_id in self.loaded_models:
                    del self.loaded_models[model_id]
                if model_id in self.model_metadata:
                    del self.model_metadata[model_id]
                logger.info(f"Unloaded model {model_id}")
                return True
        except Exception as e:
            logger.error(f"Failed to unload model {model_id}: {str(e)}")
            return False
    
    def is_model_loaded(self, model_id: str) -> bool:
        """Check if a model is loaded"""
        return model_id in self.loaded_models
    
    def get_model_metadata(self, model_id: str) -> Optional[Dict[str, Any]]:
        """Get metadata for a loaded model"""
        return self.model_metadata.get(model_id)
    
    def predict(self, model_id: str, input_tensor: torch.Tensor) -> Optional[torch.Tensor]:
        """Make a prediction using a loaded model"""
        try:
            with self._lock:
                if model_id not in self.loaded_models:
                    logger.error(f"Model {model_id} not loaded")
                    return None
                
                model = self.loaded_models[model_id]
                
                # Ensure input is on the same device as model
                device = next(model.parameters()).device
                input_tensor = input_tensor.to(device)
                
                # Make prediction
                with torch.no_grad():
                    output = model(input_tensor)
                
                return output
                
        except Exception as e:
            logger.error(f"Prediction failed for model {model_id}: {str(e)}")
            return None
    
    def _extract_model_metadata(self, model: torch.nn.Module, model_path: str) -> Dict[str, Any]:
        """Extract metadata from a PyTorch model"""
        metadata = {
            "file_size": os.path.getsize(model_path),
            "parameters": sum(p.numel() for p in model.parameters()),
            "trainable_parameters": sum(p.numel() for p in model.parameters() if p.requires_grad),
        }
        
        # Try to determine input shape from first layer
        try:
            if hasattr(model, 'features') and len(model.features) > 0:
                first_layer = model.features[0]
            elif hasattr(model, 'conv1'):
                first_layer = model.conv1
            elif hasattr(model, 'fc') and hasattr(model.fc, 'in_features'):
                # For fully connected models
                metadata["input_features"] = model.fc.in_features
                return metadata
            else:
                first_layer = None
            
            if first_layer and hasattr(first_layer, 'in_channels'):
                metadata["input_channels"] = first_layer.in_channels
                if hasattr(first_layer, 'kernel_size'):
                    metadata["kernel_size"] = first_layer.kernel_size
                    
        except Exception as e:
            logger.warning(f"Could not extract detailed metadata: {str(e)}")
        
        return metadata
    
    def validate_model_file(self, file_path: str) -> tuple[bool, str]:
        """Validate that a file is a valid PyTorch model"""
        try:
            # Check file extension
            if not file_path.endswith('.pth'):
                return False, "File must have .pth extension"
            
            # Check if file exists and is readable
            if not os.path.exists(file_path):
                return False, "File does not exist"
            
            # Try to load the model to validate it
            torch.load(file_path, map_location='cpu', weights_only=False)
            return True, "Model file is valid"
            
        except Exception as e:
            return False, f"Invalid model file: {str(e)}"

# Global model manager instance
model_manager = ModelManager()
