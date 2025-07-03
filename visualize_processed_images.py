#!/usr/bin/env python3
"""
Visualize the processed chart images and show their exact shape/appearance
before being fed into the neural network model
"""
import sys
import torch
import numpy as np
from PIL import Image
import os
sys.path.append('./server/ml')
from predictor import transformOneImage

def visualize_processed_chart():
    """Show the visual appearance and exact dimensions of processed chart"""
    
    # Use your exact chart file
    chart_path = "./attached_assets/U_2025-02-13_2025-03-13_2025-03-13_1751532219332.png"
    lookback_days = 20
    
    print("=" * 80)
    print("PROCESSED CHART IMAGE VISUALIZATION")
    print("=" * 80)
    print(f"Input: {chart_path}")
    print(f"Lookback Days: {lookback_days}")
    
    # Load and show original image info
    with Image.open(chart_path) as original:
        print(f"\n📊 ORIGINAL CHART:")
        print(f"   Size: {original.size} pixels")
        print(f"   Mode: {original.mode}")
        print(f"   Format: {original.format}")
        
    # Process the image using your exact transformation
    folder_path = os.path.dirname(chart_path)
    file_name = os.path.basename(chart_path)
    if '.' in file_name:
        file_name = file_name.rsplit('.', 1)[0]
    
    # Transform using your exact function
    processed_tensor = transformOneImage(lookback_days, file_name, folder_path, ".png")
    
    print(f"\n🔄 PROCESSED TENSOR:")
    print(f"   Shape: {processed_tensor.shape}")
    print(f"   Data type: {processed_tensor.dtype}")
    print(f"   Value range: [{processed_tensor.min():.1f}, {processed_tensor.max():.1f}]")
    print(f"   Unique values: {torch.unique(processed_tensor)}")
    print(f"   Memory size: {processed_tensor.numel() * 4} bytes")
    
    # Convert to numpy for visualization
    tensor_array = processed_tensor.squeeze().numpy()  # Remove channel dimension for display
    
    print(f"\n📐 TENSOR DIMENSIONS:")
    print(f"   Original chart: 903 × 936 pixels")
    print(f"   Processed tensor: {tensor_array.shape[1]} × {tensor_array.shape[0]} pixels")
    print(f"   Reduction factor: {903/tensor_array.shape[1]:.1f}x width, {936/tensor_array.shape[0]:.1f}x height")
    print(f"   Total pixels: {tensor_array.size:,} (from {903*936:,})")
    
    # Analyze pixel distribution
    total_pixels = tensor_array.size
    white_pixels = np.sum(tensor_array == 255.0)
    black_pixels = np.sum(tensor_array == 0.0)
    
    print(f"\n🎨 PIXEL COMPOSITION:")
    print(f"   Black pixels (0.0): {black_pixels:,} ({black_pixels/total_pixels*100:.1f}%)")
    print(f"   White pixels (255.0): {white_pixels:,} ({white_pixels/total_pixels*100:.1f}%)")
    print(f"   Total pixels: {total_pixels:,}")
    
    # Show the actual visual pattern as ASCII art
    print(f"\n🖼️  VISUAL REPRESENTATION (ASCII ART):")
    print(f"   Showing {tensor_array.shape[0]} rows × {tensor_array.shape[1]} columns")
    print(f"   '█' = white pixel (255.0), '·' = black pixel (0.0)")
    print("   " + "─" * 66)
    
    # Display the tensor as ASCII art (scaled down for readability)
    for row in range(0, tensor_array.shape[0], 2):  # Show every 2nd row
        line = "   "
        for col in range(0, tensor_array.shape[1], 2):  # Show every 2nd column
            if tensor_array[row, col] == 255.0:
                line += "█"
            else:
                line += "·"
        print(line)
    
    print("   " + "─" * 66)
    
    # Show detailed corner samples
    print(f"\n🔍 DETAILED PIXEL VALUES:")
    print(f"   Top-left corner (5×5):")
    for i in range(min(5, tensor_array.shape[0])):
        row_values = []
        for j in range(min(5, tensor_array.shape[1])):
            row_values.append(f"{tensor_array[i, j]:5.0f}")
        print(f"     [{', '.join(row_values)}]")
    
    print(f"\n   Bottom-right corner (5×5):")
    start_row = max(0, tensor_array.shape[0] - 5)
    start_col = max(0, tensor_array.shape[1] - 5)
    for i in range(start_row, tensor_array.shape[0]):
        row_values = []
        for j in range(start_col, tensor_array.shape[1]):
            row_values.append(f"{tensor_array[i, j]:5.0f}")
        print(f"     [{', '.join(row_values)}]")
    
    # Add batch dimension for model input format
    model_input = torch.from_numpy(tensor_array).unsqueeze(0).unsqueeze(0)  # (1, 1, H, W)
    
    print(f"\n🤖 MODEL INPUT FORMAT:")
    print(f"   Shape: {model_input.shape}")
    print(f"   Format: (batch_size, channels, height, width)")
    print(f"   Batch size: {model_input.shape[0]}")
    print(f"   Channels: {model_input.shape[1]} (grayscale)")
    print(f"   Height: {model_input.shape[2]} pixels")
    print(f"   Width: {model_input.shape[3]} pixels")
    
    print(f"\n✅ READY FOR MODEL:")
    print(f"   This {model_input.shape} tensor is exactly what gets fed into Model20d")
    print(f"   The model will process these {total_pixels:,} binary pixels")
    print(f"   to make its Up/Down prediction")
    
    return model_input

if __name__ == "__main__":
    tensor = visualize_processed_chart()
    print(f"\nFinal tensor shape: {tensor.shape}")