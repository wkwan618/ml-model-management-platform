#!/usr/bin/env python3
"""
Test the exact chart user provided to understand the confidence difference
"""
import sys
import torch
import os
sys.path.append('./server/ml')
from models import Model20d
from predictor import transformOneImage

def test_exact_chart():
    """Test user's exact chart file"""
    
    # User's exact chart file
    chart_path = "./attached_assets/U_2025-02-13_2025-03-13_2025-03-13_1751532219332.png"
    model_path = "./uploads/cnn20250627_20_5_mix-13.pth"
    
    print("Testing with user's exact chart...")
    print(f"Chart: {chart_path}")
    print(f"Model: {model_path}")
    
    # Transform image using user's exact logic
    print("\n1. Transforming image...")
    folder_path = os.path.dirname(chart_path)
    file_name = os.path.basename(chart_path)
    
    # Remove extension for user's transformOneImage function
    if '.' in file_name:
        file_name = file_name.rsplit('.', 1)[0]
    
    try:
        # Use user's exact transformOneImage function
        vectorImage = transformOneImage(20, file_name, folder_path, ".png")
        print(f"   Transform successful: {vectorImage.shape}")
        print(f"   Min: {vectorImage.min():.4f}, Max: {vectorImage.max():.4f}")
        
        # Convert to tensor exactly like user's code
        x = torch.from_numpy(vectorImage.numpy()).unsqueeze(0)
        print(f"   Final tensor shape: {x.shape}")
        
        # Load model exactly like user's code
        print("\n2. Loading model...")
        model = Model20d()
        checkpoint = torch.load(model_path, map_location=torch.device('cpu'))
        model.load_state_dict(checkpoint['model_state_dict'])
        model.eval()
        print("   Model loaded successfully")
        
        # Predict exactly like user's code
        print("\n3. Making prediction...")
        with torch.no_grad():
            outputs = model(x)
            probabilities = torch.softmax(outputs, dim=1)
            
            # Use user's exact indexing
            upProbability = probabilities[0][0].item()
            downProbability = probabilities[0][1].item()
            prediction = "Up" if upProbability > downProbability else "Down"
            
            print(f"   Raw outputs: {outputs}")
            print(f"   Probabilities: {probabilities}")
            print(f"   Up: {upProbability:.6f} ({upProbability:.2%})")
            print(f"   Down: {downProbability:.6f} ({downProbability:.2%})")
            print(f"   Prediction: {prediction}")
            
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_exact_chart()