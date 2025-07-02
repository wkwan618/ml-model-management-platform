import os
import shutil
from concurrent.futures import ProcessPoolExecutor
from typing import Dict, Any
import gc
import matplotlib.pyplot as plt

from commonPyLib.mlChart.createOneChart import createOneChart


def processChart(fileName: str, rowData: Dict[str, Any], lookbackDays: int, chartsFolderPath: str, forceClean: bool = False) -> None:            
    try:
        createOneChart(
            tradingDates=rowData["dataObj"]["tradingDate"][0:lookbackDays],
            closes=rowData["dataObj"]["close"][0:lookbackDays],
            volumes=rowData["dataObj"]["volume"][0:lookbackDays],
            opens=rowData["dataObj"]["open"][0:lookbackDays],
            highs=rowData["dataObj"]["high"][0:lookbackDays],
            lows=rowData["dataObj"]["low"][0:lookbackDays],
            movingAverages=rowData["dataObj"]["movingAverage"][0:lookbackDays],
            lookbackDays=lookbackDays,
            folderPath=chartsFolderPath,
            fileName=fileName,
            forceClean=forceClean
        )
    finally:
        # Ensure matplotlib resources are cleaned up
        plt.close('all')
        gc.collect()

def createCharts(
        graphData: dict, 
        lookbackDays: int, 
        chartsFolderPath: str, 
        isDebug: bool, 
        removeExistingFiles: bool = True, 
        isReCreate: bool = False,
        maxWorkers: int = None
    ):
    
    # Delete all files and folders in the output directory
    if removeExistingFiles:
        if os.path.exists(chartsFolderPath):
            shutil.rmtree(chartsFolderPath)
        os.makedirs(chartsFolderPath)

    allKeys = list(graphData.keys())
    existedKeys = []
    nonExistedKeys = []
    for filename in os.listdir(chartsFolderPath):
        existedKeys.append(filename.split(".")[0])

    for key in allKeys:
        if key not in existedKeys:
            nonExistedKeys.append(key)

    print(f"Total Data: {len(graphData)}")
    print(f"Existed Charts: {len(existedKeys)}")
    print(f"Non Existed Charts: {len(nonExistedKeys)}")

    if len(nonExistedKeys) == 0:
        print("No new charts to create")
        return

    allKeys = []
    existedKeys = []

    # Use ProcessPoolExecutor with user-specified maxWorkers
    actual_workers = min(maxWorkers, len(nonExistedKeys))  # Ensure we don't create more processes than needed
    with ProcessPoolExecutor(max_workers=actual_workers) as executor:
        futures = []
        for fileName in nonExistedKeys:
            future = executor.submit(processChart, fileName, graphData[fileName], lookbackDays, chartsFolderPath, forceClean=True)
            futures.append(future)
            
            # Process in smaller batches to manage memory
            if len(futures) >= actual_workers:
                for f in futures:
                    f.result()
                    # Force cleanup after each chart
                    plt.close('all')
                    gc.collect()
                futures = []
        
        # Process any remaining futures
        for future in futures:
            future.result()
            # Force cleanup after each chart
            plt.close('all')
            gc.collect()
        
        # Final cleanup
        plt.close('all')
        gc.collect()