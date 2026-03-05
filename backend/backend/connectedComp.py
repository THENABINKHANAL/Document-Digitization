from PIL import Image
import numpy as np
from sklearn.cluster import KMeans
from .table_bbox_completer import getCompleteGrid, TableBBoxCompleter
def rgb_to_lab(r, g, b):
    """
    Convert sRGB values (0-255) to CIE LAB.
    """
    # 1) Normalize to [0, 1]
    rgb = np.array([r, g, b]) / 255.0
    
    # 2) Linearize sRGB
    def linearize(c):
        return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    
    rgb_lin = linearize(rgb)
    
    # 3) Convert to XYZ (D65)
    M = np.array([
        [0.4124, 0.3576, 0.1805],
        [0.2126, 0.7152, 0.0722],
        [0.0193, 0.1192, 0.9505]
    ])
    xyz = M.dot(rgb_lin)
    
    # Reference white (D65)
    white = np.array([0.95047, 1.00000, 1.08883])
    
    # 4) XYZ to Lab helper
    def f(t):
        delta = 6/29
        return np.where(t > delta**3, np.cbrt(t), t / (3 * delta**2) + 4/29)
    
    xyz_ratio = xyz / white
    f_xyz = f(xyz_ratio)
    
    L = 116 * f_xyz[1] - 16
    a = 500 * (f_xyz[0] - f_xyz[1])
    b = 200 * (f_xyz[1] - f_xyz[2])
    
    return L, a, b

def delta_e_ciede2000(L1, a1, b1, L2, a2, b2):
    """
    Compute Delta E (CIEDE2000) between two Lab colors.
    """
    # Helper functions
    def deg2rad(deg): return deg * (np.pi / 180)
    def rad2deg(rad): return rad * (180 / np.pi)
    def mean_angle(u, v):
        return 0.5 * (u + v + (u - v > 180) * -360 + (v - u > 180) * 360)
    
    # Step 1: Calculate C', h' for both colors
    C1 = np.sqrt(a1**2 + b1**2)
    C2 = np.sqrt(a2**2 + b2**2)
    C_avg = (C1 + C2) / 2
    
    G = 0.5 * (1 - np.sqrt((C_avg**7) / (C_avg**7 + 25**7)))
    a1p = (1 + G) * a1
    a2p = (1 + G) * a2
    
    C1p = np.sqrt(a1p**2 + b1**2)
    C2p = np.sqrt(a2p**2 + b2**2)
    
    hp1 = np.degrees(np.arctan2(b1, a1p)) % 360
    hp2 = np.degrees(np.arctan2(b2, a2p)) % 360
    
    # Step 2: Delta L', Delta C', Delta H'
    dLp = L2 - L1
    dCp = C2p - C1p
    dhp = hp2 - hp1
    dhp -= (dhp > 180) * 360
    dhp += (dhp < -180) * 360
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp / 2))
    
    # Step 3: Averages
    Lp_avg = (L1 + L2) / 2
    Cp_avg = (C1p + C2p) / 2
    hp_avg = mean_angle(hp1, hp2)
    
    # Step 4: Weighting functions
    T = 1 - 0.17 * np.cos(deg2rad(hp_avg - 30)) + \
        0.24 * np.cos(deg2rad(2 * hp_avg)) + \
        0.32 * np.cos(deg2rad(3 * hp_avg + 6)) - \
        0.20 * np.cos(deg2rad(4 * hp_avg - 63))
    
    dTheta = 30 * np.exp(-((hp_avg - 275) / 25) ** 2)
    Rc = 2 * np.sqrt((Cp_avg**7) / (Cp_avg**7 + 25**7))
    
    SL = 1 + ((0.015 * (Lp_avg - 50) ** 2) / np.sqrt(20 + (Lp_avg - 50) ** 2))
    SC = 1 + 0.045 * Cp_avg
    SH = 1 + 0.015 * Cp_avg * T
    RT = -np.sin(deg2rad(2 * dTheta)) * Rc
    
    # Step 5: Final Delta E
    delta_E = np.sqrt(
        (dLp / SL) ** 2 +
        (dCp / SC) ** 2 +
        (dHp / SH) ** 2 +
        RT * (dCp / SC) * (dHp / SH)
    )
    
    return delta_E


def get_diff_score(rgb1, rgb2):
    """
    Compute the perceptual difference (ΔE₀₀) between two colors,
    where rgb1 and rgb2 are any sequence or array of three ints [R G B].

    Parameters:
        rgb1, rgb2: array-like of shape (3,), values 0–255

    Returns:
        float: CIEDE2000 ΔE between the two colors
    """
    # unpack into r, g, b
    r1, g1, b1 = rgb1
    r2, g2, b2 = rgb2

    # convert to Lab
    L1, a1, b1 = rgb_to_lab(r1, g1, b1)
    L2, a2, b2 = rgb_to_lab(r2, g2, b2)

    # compute ΔE00
    return delta_e_ciede2000(L1, a1, b1, L2, a2, b2)



def get_background_color_corner(image_path, sample_size=10):
    """
    Estimate the background color by sampling the corners of the image.

    Parameters:
        image_path (str): Path to the image file.
        sample_size (int): Number of pixels to sample from each corner.

    Returns:
        numpy.ndarray: Estimated background color as an array [R G B].
    """
    img = Image.open(image_path).convert('RGB')
    arr = np.array(img)

    # sample four corners
    corners = np.concatenate([
        arr[:sample_size, :sample_size].reshape(-1, 3),   # top-left
        arr[:sample_size, -sample_size:].reshape(-1, 3),  # top-right
        arr[-sample_size:, :sample_size].reshape(-1, 3),  # bottom-left
        arr[-sample_size:, -sample_size:].reshape(-1, 3), # bottom-right
    ], axis=0)

    # mean color as int array
    mean_color = np.mean(corners, axis=0).astype(int)
    return mean_color

def get_background_color_kmeans(image_path, n_clusters=3, sample_fraction=0.1):
    """
    Estimate the background color by clustering the image colors via KMeans.

    Parameters:
        image_path (str): Path to the image file.
        n_clusters (int): Number of clusters for KMeans.
        sample_fraction (float): Fraction of pixels to sample for clustering.

    Returns:
        numpy.ndarray: Estimated background color as an array [R G B].
    """
    img = Image.open(image_path).convert('RGB')
    pixels = np.array(img).reshape(-1, 3)

    # sample a subset
    n_samples = int(len(pixels) * sample_fraction)
    idx = np.random.choice(len(pixels), n_samples, replace=False)
    sample = pixels[idx]

    kmeans = KMeans(n_clusters=n_clusters, random_state=0)
    labels = kmeans.fit_predict(sample)
    centers = kmeans.cluster_centers_.astype(int)

    # pick the largest cluster
    counts = np.bincount(labels)
    bg_color = centers[np.argmax(counts)]
    return bg_color


def searchConnectedComp(pil_image):
    width, height = pil_image.size
    pil_image = pil_image.convert('RGB')
    pixels = np.array(pil_image)
    
    indexed = np.full((height, width), fill_value=-1, dtype=int)
    index_store = {}
    index_count = 0   # start from 0 or 1, up to you


    def add_to_map(label, coords):
        index_store.setdefault(label, []).append(coords)

    for i in range(height):
        for j in range(width):
            pixel = pixels[i, j]
            #if get_diff_score(bg_color, pixel) > 2:
            #    continue

            neighbors = []
            if i > 0 and get_diff_score(pixels[i-1, j], pixel) < 5 and indexed[i-1, j] != -1:
                neighbors.append(indexed[i-1, j])
            if j > 0 and get_diff_score(pixels[i, j-1], pixel) < 5 and indexed[i, j-1] != -1:
                neighbors.append(indexed[i, j-1])

            if not neighbors:
                # new component
                label = index_count
                index_count += 1
            else:
                # pick the smallest existing label
                label = min(neighbors)
                # union any differing labels
                for other in neighbors:
                    if other != label:
                        # merge other → label
                        for (x, y) in index_store[other]:
                            indexed[x, y] = label
                            add_to_map(label, (x, y))
                        del index_store[other]

            indexed[i, j] = label
            add_to_map(label, (i, j))

    return indexed, index_store


def getSparseCells(pil_image):
    bboxes = []
    indexed, index_store = searchConnectedComp(pil_image)
    
    # — draw bounding boxes from tuple lists —
    for label, coords in index_store.items():
        # Skip label 0, or if coords is empty, or if fewer than 20 points
        if label == 0 or not coords or len(coords) < 0:
            continue

        # Assume each coords entry is (y, x) instead of (x, y).
        ys, xs = zip(*coords)
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        width_, height_ = x1 - x0, y1 - y0

        if width_<=20 or height_<=20:
            continue

        bboxes.append([x0, y0, x1, y1])
    print("Total bboxes: ",len(bboxes))
    
    completeGrid = getCompleteGrid(bboxes)
    print("Rows: ", completeGrid['n_rows'], " Columns: ", completeGrid['n_cols'])
    return completeGrid
        
    

import numpy as np
from sklearn.cluster import DBSCAN

def cluster_bboxes_dbscan(bboxes, eps=50, min_samples=2, use_centers=True):
    """
    Cluster bounding boxes using DBSCAN (automatically finds number of clusters).
    
    Parameters:
    - bboxes: array-like of shape (N, 4), where each row is [x_min, y_min, x_max, y_max]
    - eps: float, maximum distance between two samples for one to be considered as in the neighborhood of the other
    - min_samples: int, minimum number of samples in a neighborhood to form a core point
    - use_centers: bool, if True cluster by center points; otherwise cluster by top-left coordinates
    
    Returns:
    - cluster_boxes: numpy array of merged bounding boxes for each cluster (excluding noise)
    - labels: numpy array of cluster labels for each input bounding box (noise = -1)
    """
    # Ensure we have a NumPy array, since list indexing with [:, 0] would fail otherwise
    bboxes = np.array(bboxes)
    
    # Compute features for clustering
    if use_centers:
        features = np.vstack([
            (bboxes[:, 0] + bboxes[:, 2]) / 2,  # x_center
            (bboxes[:, 1] + bboxes[:, 3]) / 2   # y_center
        ]).T
    else:
        features = bboxes[:, :2]  # [x_min, y_min]
    
    # Run DBSCAN
    db = DBSCAN(eps=eps, min_samples=min_samples)
    labels = db.fit_predict(features)
    
    # Merge boxes for each cluster label (excluding noise = -1)
    unique_labels = [label for label in set(labels) if label >= 0]
    cluster_boxes = []
    
    for cluster_label in unique_labels:
        cluster_mask = (labels == cluster_label)
        cluster_subset = bboxes[cluster_mask]
        
        x_min = np.min(cluster_subset[:, 0])
        y_min = np.min(cluster_subset[:, 1])
        x_max = np.max(cluster_subset[:, 2])
        y_max = np.max(cluster_subset[:, 3])
        
        cluster_boxes.append([x_min, y_min, x_max, y_max])
    
    return np.array(cluster_boxes), labels

def getbboxes(image_path, coords):
    indexed, index_store = searchConnectedComp(image_path)

    bboxes = []

    for label, coords in index_store.items():
        # Skip label 0, or if coords is empty, or if fewer than 20 points
        if label == 0 or not coords or len(coords) < 0:
            continue

        # Assume each coords entry is (y, x) instead of (x, y).
        ys, xs = zip(*coords)
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        width_, height_ = x1 - x0, y1 - y0

        if width_==1 or height_==1:
            continue

        bboxes.append([x0, y0, x1, y1])

    cluster_bboxes, _ = cluster_bboxes_dbscan(bboxes, eps=5, min_samples=2, use_centers=True)


