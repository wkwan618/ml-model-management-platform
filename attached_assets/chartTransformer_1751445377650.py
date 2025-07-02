from commonPyLib.mlChart.transformOneImage import transformOneImage
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import os

def processOneImage(fileName: str, value: dict, lookbackDays: int, chartsFolderPath: str, fileExtension: str = ".png"):
    try:
        vectorImage = transformOneImage(lookbackDays, fileName, chartsFolderPath, fileExtension)
        y = value["change"]
        if y > 0:
            y = [1, 0]  # Up
        else:
            y = [0, 1]  # Down
        x = vectorImage.tolist()
        return x, y, True, None
    except Exception as e:
        return None, None, False, str(e)

def chartDataTransformers(
        lookbackDays: int, 
        graphData: dict, 
        chartsFolderPath: str, 
        fileExtension: str = ".png",
        processedXFile: str = None, 
        processedYFile: str = None,
        maxWorkers: int = 5000
    ):
    print("\nStarting chart data transformation...")
    print(f"Total charts to process: {len(graphData)}")
    
    # Check which charts exist in the folder
    existing_charts = set(f.split('.')[0] for f in os.listdir(chartsFolderPath) if f.endswith(fileExtension))
    missing_charts = set(graphData.keys()) - existing_charts
    print(f"Charts found in folder: {len(existing_charts)}")
    print(f"Missing charts: {len(missing_charts)}")
    if missing_charts:
        print("First 5 missing charts:", list(missing_charts)[:5])
    
    actual_workers = min(maxWorkers, len(graphData))
    print(f"Using {actual_workers} workers")
    xList = []
    yList = []
    
    processed_count = 0
    failed_count = 0
    failure_reasons = {}

    with ThreadPoolExecutor(max_workers=actual_workers) as executor:
        print(f"Processing {len(graphData)} charts with {actual_workers} workers...")
        futures = []
        for fileName, value in graphData.items():
            if fileName in existing_charts and abs(value["change"]) >= 0.01:
                print(f"Processing {fileName}...")
                futures.append(
                    executor.submit(processOneImage, fileName, value, lookbackDays, chartsFolderPath, fileExtension)
                )
        
        print(f"checkpoint 1")
        
        for future in futures:
            x, y, success, error = future.result()
            if success:
                xList.append(x)
                yList.append(y)
                processed_count += 1
            else:
                failed_count += 1
                if error not in failure_reasons:
                    failure_reasons[error] = 0
                failure_reasons[error] += 1

    print("\nTransformation Summary:")
    print(f"Successfully processed: {processed_count}")
    print(f"Failed to process: {failed_count}")
    if failure_reasons:
        print("\nFailure reasons:")
        for reason, count in failure_reasons.items():
            print(f"  - {reason}: {count}")

    if processed_count > 0:
        np.save(processedXFile, xList)
        np.save(processedYFile, yList)
        print(f"\nSaved processed data to {processedXFile} and {processedYFile}")
        print(f"X shape: {len(xList)} samples")
        print(f"Y shape: {len(yList)} samples")
    else:
        print("\nNo data was processed successfully!")

