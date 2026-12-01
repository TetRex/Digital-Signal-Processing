# Lab 11: Studded Tire Checkpoint (Image Processing Final Project)

A roadside camera must decide whether a passing car has **studded** or **non-studded** tires. This study compares three options under realistic degradations (motion blur, low light, noise):

- a classical image-processing pipeline;
- the supplied pretrained YOLO11n-cls classifier;
- a hybrid of the two (classical restoration in front of YOLO).

It ends with a recommendation to the city council.

All numbers below come from the executed notebook. The test set has 74 images, so every accuracy carries a bootstrap 95 % confidence interval.

---

## Files

- [`studded_tire_student_starter.ipynb`](studded_tire_student_starter.ipynb): the course's starter notebook, completed and executed. It holds all the code, the outputs, the written answers and the memo. The given helper functions and seeds are unchanged; only the `TODO` parts are filled in.
- [`best.pt`](best.pt): the supplied YOLO11n-cls model (classes `nst`, `st`). It is used as is and not retrained.
- `results/`: the figures and CSV tables written by the notebook. The main ones:
  - [`p6_results.csv`](results/p6_results.csv): accuracy, precision, recall, F1 and the accuracy CI for every classifier × condition × preprocessing.
  - [`p6_paired_bootstrap.csv`](results/p6_paired_bootstrap.csv): paired bootstrap CIs of the accuracy differences.
  - [`p7_threshold_test.csv`](results/p7_threshold_test.csv): YOLO at the chosen threshold, per condition.
- `data/` (created by the notebook, not committed): the extracted originals in `data/original/` and the degraded and restored copies in `data/blur/`, `data/lowlight/`, `data/combined/` and `data/restored/`. The original images are only read, never overwritten.
- The dataset zip (`dataset_v2_split-*.zip`, 500 images) is the course's and is not committed.

## How to run

The notebook needs Python 3.10–3.12 and runs on the CPU in about 5 minutes. Put the dataset zip and `best.pt` next to the notebook (locally) or in `/content` (Colab). The CONFIG cell finds them in either place.

```bash
cd "Image Processing Bonus Project/Lab11"
python3.11 -m venv .venv && source .venv/bin/activate
pip install ultralytics scikit-image scikit-learn opencv-python pandas matplotlib jupyter
jupyter nbconvert --to notebook --execute --inplace studded_tire_student_starter.ipynb   # or open it in Jupyter / Colab
```

Versions used for the committed outputs: Python 3.11, ultralytics 8.4.224, torch 2.15.0, OpenCV 5.1.0, scikit-image 0.26.0, scikit-learn 1.9.1. All seeds are fixed (`SEED = 42`, and `seed + i` for the noise on image *i*).

**Hardware note:** the notebook was executed on a local Apple M1 Pro CPU, not on the Colab CPU the assignment names. The timings below are therefore from that machine; a Colab CPU runtime (2 vCPUs) will be slower.

---

## Part 0: Data audit

| Split | Images | Studded (`st`) | Non-studded (`nst`) | Median size |
|---|---|---|---|---|
| train | 350 | 175 | 175 | 261 × 261 |
| val | 76 | 38 | 38 | 261 × 261 |
| test | 74 | 37 | 37 | 261 × 261 |

Every split is balanced. Image sizes range from about 190 px to 960 × 720 px, and larger images are shrunk so the longest side is at most 512 px.

![8 images per class](results/p0_grid.png)

**There is leakage between the splits.** A perceptual-hash audit finds 26 near-duplicate pairs. 11 of them cross splits (3 of the 74 test images and 5 of the 76 validation images have a copy in another split), and 1 pair has conflicting labels. The fix is to split by near-duplicate group. The given split is kept so that results stay comparable, and the leakage is reported instead.

**Three things make the task hard:**

1. **Studs are a few pixels wide.** They are 1–2 px on a whole-wheel photo and 10–15 px on a close-up.
2. **Many things look like studs.** Stones, salt and dirt in the tread, sipe edges, wet reflections and sidewall lettering all form small bright spots.
3. **The classes also differ in photo style.** Non-studded tires are mostly clean catalog shots on white; studded tires are mostly real-life close-ups. A model can learn the style instead of the studs.

## Part 1: Classical toolbox and stud-candidate detector

![Toolbox](results/p1_toolbox.png)

The detector runs CLAHE, then a white top-hat, then a threshold of max(Otsu, `min_thr`), then connected components with a size filter. I added a roundness filter: a blob is kept only if area ÷ bounding box ≥ 0.55 and its aspect ratio is ≤ 1.6, because studs are round and tread edges are long and thin.

The parameters were tuned on validation only, using the ROC-AUC of the blob count as the criterion. The chosen setting is a top-hat of 11 × 11, `min_thr` = 80, area 6–150 px and roundness 0.55.

![Candidate counts](results/p1_boxplot.png)

**The detector separates the classes only weakly.**

- The validation AUC of the blob count is **0.607**. Without the roundness filter the best setting reaches only 0.526.
- Dividing by the number of edge pixels raises the AUC to 0.70, because most false blobs come from textured background.
- Median counts on validation are 29 (studded) and 26 (non-studded).

![Works and fails](results/p1_works_fails.png)

**Why it fails:**

- On small, distant tires each stud is 1–3 px and gets lost.
- Gravel, leaves and bright stones in a worn winter tread pass every filter.
- The studded "success" with 156 blobs gets most of them from leaves on the grass, so it succeeds for the wrong reason.

## Part 2: Classical classifier baseline

The features are the 4 blob statistics plus a HOG descriptor (128 × 128 input, 1764 values). They feed a StandardScaler and an RBF SVM. C was chosen on validation from 0.1, 1, 10 and 100: **C = 10**, with a validation accuracy of 0.737.

| Test (once) | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|
| Classical (HOG + blobs + SVM) | **0.662** [0.554, 0.770] | 0.658 | 0.676 | 0.667 |

![Confusion matrix, classical](results/p2_confusion_classical.png)

## Part 3: YOLO baseline

| Test | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|
| YOLO11n-cls | **0.905** [0.838, 0.960] | 0.841 | 1.000 | 0.914 |

![Confusion matrix, YOLO](results/p3_confusion_yolo.png)

**All 7 errors are false positives**: non-studded tires called studded. No studded tire is missed.

![Most confident wrong predictions](results/p3_confident_wrong.png)

**The confidently wrong images are all real-life photos of used winter tires.** Their treads have dense sipes and white specks of stones, salt or dirt, which is the photo style of most studded training images. Their confidences are 0.97, 0.83, 0.81, 0.75, 0.70 and 0.62.

**Inference time (CPU, one image at a time, mean over 50 test images):**

| Model | ms per image |
|---|---|
| YOLO11n-cls, all 7 PyTorch threads | 6.7 |
| YOLO11n-cls, 2 threads | 6.3 |
| YOLO11n-cls, 1 thread | 6.8 |
| Classical (blob features + HOG + SVM) | 4.1 |
| *Preprocessing:* CLAHE | 1.0 |
| *Preprocessing:* Wiener, 512 px colour image | 9.8 |
| *Preprocessing:* bonus pipeline, estimators only (clean image) | 28.4 |
| *Preprocessing:* bonus pipeline, full (gamma + NLM denoising + Wiener) | 188.1 |

The preprocessing rows are measured in the bonus cell.

## Part 4: Simulated degradations

Degraded copies of the validation and test images are made with a fixed seed per image. The physical order is blur, then darkening, then sensor noise.

| Condition | Definition | PSNR (dB) | SSIM |
|---|---|---|---|
| `blur_L5` | 1 × 5 horizontal box | 23.9 | 0.759 |
| `blur_L15` (reference) | 1 × 15 | 19.7 | 0.461 |
| `blur_L25` | 1 × 25 | 18.5 | 0.376 |
| `blur_L35` | 1 × 35 | 17.8 | 0.335 |
| `dark_g1.5_s5` | γ = 1.5, σ = 5 | 18.6 | 0.836 |
| `dark_g2.5_s15` | γ = 2.5, σ = 15 | 12.2 | 0.420 |
| `combined` | L = 15, γ = 2.0, σ = 10 | 12.6 | 0.250 |

PSNR and SSIM are means over the test set, measured against the originals.

![Before/after grid](results/p4_degradations.png)

## Part 5: Restoration

**Wiener deconvolution** is my own FFT implementation, $W = H^* / (|H|^2 + K)$, applied per colour channel. K was tuned on the validation `blur_L15` images, and **K = 0.01** gave the highest mean PSNR (22.5 dB, compared with 20.1 dB for the blurred input).

![Wiener: known and wrong kernel](results/p5_wiener.png)
![Wiener crop](results/p5_wiener_crop.png)

| Wiener on test `blur_L15` | PSNR (dB) | SSIM |
|---|---|---|
| no restoration | 19.7 | 0.461 |
| assumed L = 9 | 18.0 | 0.298 |
| **known L = 15** | **22.3** | **0.740** |
| assumed L = 21 | 16.5 | 0.296 |

**A wrong kernel is worse than doing nothing.** The box kernel's spectrum $H(u)$ is zero at multiples of $N/L$. Wiener divides by the *assumed* $H$:

- **Kernel too short (9):** it does not undo the full smear, so residual blur remains, plus ripples where the true and assumed spectra disagree.
- **Kernel too long (21):** it boosts frequencies near its own zeros, where the true image still has blur and noise. Every edge then gets horizontal echoes about L px apart, which shows as vertical stripes and doubled stud highlights.

**Low-light restoration** applies inverse gamma, then non-local-means denoising, then CLAHE.

![Low-light restoration](results/p5_lowlight.png)

| Condition | PSNR before | after | SSIM before | after | PSNR after, without CLAHE |
|---|---|---|---|---|---|
| blur_L5 (Wiener) | 23.9 | 27.8 | 0.759 | 0.922 | – |
| blur_L15 (Wiener) | 19.7 | 22.3 | 0.461 | 0.740 | – |
| blur_L25 (Wiener) | 18.5 | 20.1 | 0.376 | 0.624 | – |
| blur_L35 (Wiener) | 17.8 | 18.8 | 0.335 | 0.548 | – |
| dark_g1.5_s5 | 18.6 | 19.4 | 0.836 | 0.830 | 33.1 |
| dark_g2.5_s15 | 12.2 | 15.3 | 0.420 | 0.580 | 19.0 |
| combined (Wiener + low light) | 12.6 | 12.3 | 0.250 | 0.302 | – |

**Higher PSNR does not always mean a better-looking image, nor a more classifiable one.**

- **CLAHE vs PSNR:** CLAHE costs 14 dB on γ = 1.5 (33.1 → 19.4 dB) because it changes contrast on purpose, even though the tread is easier to see.
- **Classification:** on γ = 2.5, the full restoration has the higher PSNR, yet YOLO does better on the unrestored image with plain CLAHE (0.88 vs 0.76).
- **Where they agree:** for blur, PSNR and accuracy rise together. Wiener at L = 15 takes PSNR from 19.7 to 22.3 dB and YOLO accuracy from 0.70 to 0.86.

## Part 6: Robustness experiment

The classifiers saw the test images in three forms: as degraded (`none`), after CLAHE (`clahe`), and after the restoration matched to the condition (`restore`). Each cell is the test accuracy. The full table with precision, recall, F1 and CIs is in [`results/p6_results.csv`](results/p6_results.csv).

| Condition | Classical, none | Classical, CLAHE | Classical, restore | YOLO, none | YOLO, CLAHE | YOLO, restore |
|---|---|---|---|---|---|---|
| original | 0.662 | 0.662 | – | **0.905** | 0.878 | – |
| blur_L5 | 0.703 | 0.676 | 0.649 | 0.905 | 0.851 | **0.932** |
| blur_L15 | 0.595 | 0.622 | 0.676 | 0.703 | 0.676 | **0.865** |
| blur_L25 | 0.554 | 0.554 | 0.622 | 0.595 | 0.595 | **0.743** |
| blur_L35 | 0.527 | 0.554 | 0.595 | 0.568 | 0.595 | **0.662** |
| dark_g1.5_s5 | 0.689 | 0.662 | 0.676 | **0.865** | 0.851 | 0.811 |
| dark_g2.5_s15 | 0.676 | 0.608 | 0.622 | 0.770 | **0.878** | 0.757 |
| combined | 0.568 | 0.595 | 0.581 | **0.662** | 0.581 | **0.662** |

![Accuracy vs blur length](results/p6_acc_vs_blur.png)

**Hybrid test: classical preprocessing helps YOLO when it matches the degradation, and does nothing or hurts otherwise.** The bracketed numbers are paired bootstrap 95 % CIs of the accuracy difference, using 1000 resamples of the same test images. A difference is called *meaningful* when its CI excludes 0.

- **Helps (meaningful):**
  - Wiener with the known kernel at L = 15: +0.16 [0.08, 0.24].
  - Wiener at L = 25: +0.15 [0.05, 0.24].
  - CLAHE on the dark γ = 2.5 images: +0.11 [0.04, 0.19].
- **No meaningful effect:**
  - CLAHE on clean images: −0.03.
  - Wiener at L = 5: +0.03.
  - Wiener at L = 35: +0.10 [−0.03, 0.22].
  - Low-light restoration: −0.05 and −0.01.
  - Restoration on the combined condition: 0.00.
  - CLAHE on the combined condition: −0.08 [−0.18, 0.01].
- **Degradations that really hurt YOLO:**
  - L = 15: −0.20 [−0.32, −0.07].
  - L = 25: −0.31.
  - L = 35: −0.34.
  - γ = 2.5, σ = 15: −0.14 [−0.23, −0.05].
  - combined: −0.24 [−0.38, −0.11].
- **Degradations that do not measurably hurt YOLO:** L = 5 (0.00) and γ = 1.5, σ = 5 (−0.04).
- **YOLO vs classical:** YOLO is better on clean images, +0.24 [0.12, 0.36]. Under degradation the gap stays meaningful only at L = 5 and γ = 1.5. At strong degradation both models are near chance.
- **Classical classifier:** none of its changes are meaningful; its intervals are about ±0.11 wide.

**Blur and darkness cause opposite errors.** Blur makes YOLO miss studs: at L = 15 it has 18 false negatives and recall 0.51. Darkness makes it see studs in noise: at γ = 2.5 it has 17 false positives and precision 0.69.

## Part 7: Threshold and speed

![PR curve on validation](results/p7_pr_val.png)

The threshold was chosen on validation as the lowest one that reaches at least 95 % precision. That gives **T = 0.476**, with validation precision and recall of 0.974 / 0.974.

| Test, YOLO at T = 0.476 | Accuracy | Precision | Recall | False positives | False negatives |
|---|---|---|---|---|---|
| original | 0.905 | 0.841 | 1.000 | 7 | 0 |
| blur_L15 | 0.703 | 0.826 | 0.514 | 4 | 18 |
| dark_g2.5_s15 | 0.757 | 0.673 | 1.000 | 18 | 0 |
| combined | 0.662 | 0.700 | 0.568 | 9 | 16 |

**The validation threshold does not transfer to test.**

- **Score ranges differ:** on validation the highest score of any non-studded tire is 0.476, but on test six non-studded tires score 0.62–0.97.
- **The validation set is too easy for YOLO:** it scores 0.987 there against 0.905 on test, because `best.pt` was most likely selected on it.
- **The validation set is too small:** 38 negatives cannot pin down a 95 % precision target.
- **Stricter thresholds on test (for information only, not used to choose):** T = 0.9 gives precision 0.969 and recall 0.838 (1 false positive, 6 false negatives). T = 0.99 gives precision 1.000 and recall 0.703.

![PR curve on test](results/p7_pr_test.png)

---

## Engineering recommendation memo

**To:** City Council, Studded Tire Pilot  **From:** Image-processing engineer  **Date:** 1 December 2026

**1. Recommendation: a hybrid system. YOLO decides; classical restoration runs in front of it; and every detection is checked by a person before a fine.**
On clean test images YOLO is correct 90.5 % of the time (95 % CI 84–96 %). The classical pipeline manages 66 % (55–77 %), and that gap of 24 points is statistically clear. Classical methods are useful as restoration in front of YOLO, not as a classifier. With motion blur of 15 pixels, Wiener deblurring raises YOLO from 70 % to 86 % (+16 points, CI +8 to +24). In dark, noisy images, contrast enhancement (CLAHE) raises it from 77 % to 88 % (+11 points, CI +4 to +19). Neither system is good enough to issue fines automatically.

**2. Which error is worse and where to set the threshold.**
A false positive is worse: it fines an innocent driver, and a few such cases would end public trust in the pilot. A missed studded tire only costs one fee, so the threshold must favour precision. Following the assignment, I chose it on the validation set as the lowest score that keeps precision ≥ 95 %, which gives T = 0.48. On the test set this threshold still produced 7 false alarms in 37 non-studded cars (precision 84 %). The validation set is too small and too easy (YOLO scores 98.7 % there, 90.5 % on test). I therefore recommend:

- treat every positive only as a flag for human review;
- re-select the threshold on a larger, independent set of real camera images;
- start the pilot at a strict threshold (around 0.9) and loosen it only if the new data supports that.

**3. When the system stops being reliable.**

- **Blur:** blur of 5 pixels does no measurable harm. At 15 pixels accuracy falls to 70 % and half of the studded tires are missed. At 25–35 pixels the system is close to guessing (57–60 %), even though deblurring recovers part of it (74 % at 25 px).
- **Light:** mild darkness (γ = 1.5, light noise) is fine (86 %). Strong darkness with heavy noise (γ = 2.5, σ = 15) drops accuracy to 77 % and, more importantly, creates false positives: 17 of 37 innocent cars are flagged.
- **Night with a speeding car** (blur + darkness + noise): accuracy is 66 % and no restoration helped.

The camera therefore needs a short exposure and its own light (for example infrared flash), keeping smear below about 5–10 pixels.

**4. Is it fast enough for an edge device?**
Yes, with one caveat. On the test computer's CPU YOLO needs about 7 ms per image, even on one thread. CLAHE adds 1 ms and Wiener deblurring 10 ms. Even ten times slower, that fits one car per second. The bottleneck is noise removal: the full night-time restoration takes about 190 ms, which a small edge computer would need a faster denoiser for. All of this must be confirmed on the actual device.

**5. What data to collect next.**

- Real roadside camera images at the real mounting angle, by day, at night, in rain and snow.
- Labels confirmed by physically checking the tires.
- More "hard negatives": worn winter tires with stones and salt in the tread, which caused every false positive we saw.
- A separate calibration set used only to set the threshold.
- A new data split by vehicle, so that near-duplicate photos cannot leak between training and testing.

---

## Bonus: challenge pipeline

The pipeline is blind: it does not know which degradation it is facing.

1. It estimates the blur length from the minimum of the horizontal-derivative autocorrelation. This finds L exactly on every validation condition.
2. It estimates the noise level with Immerkær's method.
3. It estimates darkness from the median brightness.
4. It then applies only what is needed: adaptive inverse gamma, then non-local-means denoising, then Wiener with the estimated L.

| YOLO accuracy | val, none | val, pipeline | test, none | test, pipeline |
|---|---|---|---|---|
| original | 0.987 | 0.987 | 0.905 | 0.892 |
| blur_L15 | 0.724 | 0.803 | 0.703 | 0.865 |
| blur_L25 | 0.579 | 0.724 | 0.595 | 0.743 |
| dark_g2.5_s15 | 0.750 | 0.842 | 0.770 | 0.770 |
| combined | 0.618 | **0.776** | 0.662 | 0.662 |

The blur gains carry over to test. The gains on darkness and on the combined condition do not, so they were partly tuned to the validation images. The full table is in [`results/bonus_challenge.csv`](results/bonus_challenge.csv).

## Limitations

- **Small test set:** 74 images give accuracy CIs about ±0.06 wide for YOLO and ±0.11 for the classical model. Most differences of a few points are not meaningful.
- **Not roadside images:** the dataset is web photos, not roadside camera frames. Viewing angle, scale and the catalog-vs-real-life style difference do not match the deployment.
- **Idealised degradations:** the motion blur is an exact horizontal box, so the "known kernel" Wiener results are an upper bound. Real blur also has rotation from the turning wheel, compression artefacts and rolling-shutter effects.
- **Hardware:** timings are from an Apple M1 Pro CPU, not from Colab or an edge device.
