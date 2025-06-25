import torch
import torchvision.transforms as transforms
from PIL import Image
import numpy as np
from typing import Tuple, Optional
import logging

logger = logging.getLogger(__name__)

class FinancialChartProcessor:
    """Image preprocessing pipeline for financial chart analysis"""
    
    def __init__(self):
        # Common preprocessing transforms
        self.base_transforms = transforms.Compose([
            transforms.Grayscale(num_output_channels=1),  # Convert to grayscale
            transforms.ToTensor(),
        ])
        
        # Standard financial chart sizes
        self.standard_sizes = {
            "32x15": (32, 15),
            "64x60": (64, 60),
            "96x180": (96, 180),
        }
    
    def preprocess_image(self, 
                        image_path: str, 
                        target_size: str = "64x60",
                        normalize: bool = True,
                        binarize: bool = False,
                        threshold: float = 0.5) -> Optional[torch.Tensor]:
        """
        Preprocess a financial chart image for model inference
        
        Args:
            image_path: Path to the input image
            target_size: Target size as string (e.g., "64x60")
            normalize: Whether to normalize pixel values
            binarize: Whether to apply binarization
            threshold: Threshold for binarization (if enabled)
        
        Returns:
            Preprocessed image tensor or None if processing fails
        """
        try:
            # Load image
            image = Image.open(image_path)
            
            # Convert to RGB if needed
            if image.mode != 'RGB':
                image = image.convert('RGB')
            
            # Get target dimensions
            if target_size not in self.standard_sizes:
                logger.warning(f"Unknown target size: {target_size}, using 64x60")
                target_size = "64x60"
            
            width, height = self.standard_sizes[target_size]
            
            # Resize image
            image = image.resize((width, height), Image.Resampling.LANCZOS)
            
            # Apply base transforms (grayscale + tensor conversion)
            tensor = self.base_transforms(image)
            
            # Apply binarization if requested
            if binarize:
                tensor = self._binarize_tensor(tensor, threshold)
            
            # Normalize if requested
            if normalize:
                tensor = self._normalize_tensor(tensor)
            
            # Add batch dimension
            tensor = tensor.unsqueeze(0)
            
            logger.info(f"Preprocessed image to shape: {tensor.shape}")
            return tensor
            
        except Exception as e:
            logger.error(f"Failed to preprocess image: {str(e)}")
            return None
    
    def _binarize_tensor(self, tensor: torch.Tensor, threshold: float) -> torch.Tensor:
        """Apply binarization to tensor"""
        return (tensor > threshold).float()
    
    def _normalize_tensor(self, tensor: torch.Tensor) -> torch.Tensor:
        """Normalize tensor values"""
        # Standard normalization for financial charts
        # You may want to adjust these values based on your training data
        mean = 0.5
        std = 0.5
        return (tensor - mean) / std
    
    def detect_chart_type(self, image_path: str) -> str:
        """
        Detect the type of financial chart (candlestick, line, etc.)
        This is a placeholder - implement based on your specific needs
        """
        try:
            image = Image.open(image_path)
            
            # Simple heuristic based on image dimensions
            width, height = image.size
            aspect_ratio = width / height
            
            if aspect_ratio > 4:
                return "long_term"
            elif aspect_ratio > 2:
                return "medium_term"
            else:
                return "short_term"
                
        except Exception as e:
            logger.error(f"Failed to detect chart type: {str(e)}")
            return "unknown"
    
    def extract_features(self, tensor: torch.Tensor) -> dict:
        """Extract basic features from preprocessed tensor"""
        try:
            features = {
                "mean_intensity": float(tensor.mean()),
                "std_intensity": float(tensor.std()),
                "min_intensity": float(tensor.min()),
                "max_intensity": float(tensor.max()),
                "shape": list(tensor.shape),
            }
            
            # Calculate intensity distribution
            hist = torch.histc(tensor, bins=10, min=0, max=1)
            features["intensity_distribution"] = hist.tolist()
            
            return features
            
        except Exception as e:
            logger.error(f"Failed to extract features: {str(e)}")
            return {}
    
    def validate_image(self, image_path: str) -> Tuple[bool, str]:
        """Validate that an image file is suitable for processing"""
        try:
            # Check if file exists
            import os
            if not os.path.exists(image_path):
                return False, "Image file does not exist"
            
            # Try to open the image
            image = Image.open(image_path)
            
            # Check image format
            if image.format not in ['PNG', 'JPEG', 'JPG']:
                return False, "Unsupported image format. Use PNG or JPEG."
            
            # Check image dimensions
            width, height = image.size
            if width < 10 or height < 10:
                return False, "Image too small (minimum 10x10 pixels)"
            
            if width > 2000 or height > 2000:
                return False, "Image too large (maximum 2000x2000 pixels)"
            
            return True, "Image is valid"
            
        except Exception as e:
            return False, f"Invalid image file: {str(e)}"

# Global image processor instance
image_processor = FinancialChartProcessor()
