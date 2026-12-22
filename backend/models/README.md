# Local pothole model weights

The configured model is `pothole_best.pt` in this directory. It is an Ultralytics YOLOv8m **detection** model, not a segmentation model. The seven model classes include `Pothole`; the API filters inference to that class. Its source repository reports pothole test precision 0.597, recall 0.440, mAP@0.5 0.468, and mAP@0.5:0.95 0.198. These are the repository's reported metrics, not independent validation.

The checkpoint was downloaded from [collabdoor/Road-Anomaly-Detection](https://github.com/collabdoor/Road-Anomaly-Detection), which lists an Apache-2.0 repository license, and verified against GitHub's blob hash. Local file SHA-256: `0ba816b66b588b6e8e8223bc8d02ed3e3c3da2c21abc3542c5a79f462c105551`. The checkpoint's base model and the Ultralytics runtime have separate AGPL-3.0 licensing terms; check the project and model licenses for your deployment before production use. The model's training set combines road anomaly datasets; see the source README for its provenance notes.

To fetch the same model from the repository root in PowerShell:

```powershell
$modelUrl = 'https://raw.githubusercontent.com/collabdoor/Road-Anomaly-Detection/main/RoadDetectionModel/RoadModel_yolov8m.pt_rounds120_b9/weights/best.pt'
Invoke-WebRequest -Uri $modelUrl -OutFile backend\models\pothole_best.pt
(Get-FileHash backend\models\pothole_best.pt -Algorithm SHA256).Hash.ToLowerInvariant()
```

The final command should print the SHA-256 shown above.

Set this in `backend/.env`:

```dotenv
POTHOLE_MODEL_PATH=models/pothole_best.pt
```

Relative paths resolve from the backend directory. Restart the API and check `GET /api/potholes/model-status`; `loaded` should be `true` with `class_names` containing `Pothole`. Weights are excluded from Git.
