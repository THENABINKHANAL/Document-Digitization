import math


class TableBBoxCompleter:
    def __init__(self, boxes, tolerance=1e-6):
        """
        boxes: list of dicts or tuples, each representing a known bounding box with keys or order:
          - dict with 'x1','y1','x2','y2' or 'x_min','y_min','x_max','y_max'
          - or tuple/list of four values (x1, y1, x2, y2)
        tolerance: numeric tolerance for clustering boundaries
        """
        self.tolerance = tolerance
        # Normalize input to list of dicts with numeric coordinates
        self.boxes = []
        for item in boxes:
            if isinstance(item, (list, tuple)) and len(item) == 4:
                x1, y1, x2, y2 = item
                self.boxes.append({'x_min': float(x1), 'y_min': float(y1), 'x_max': float(x2), 'y_max': float(y2)})
            elif isinstance(item, dict):
                # support keys
                x_min = item.get('x1', item.get('x_min', None))
                y_min = item.get('y1', item.get('y_min', None))
                x_max = item.get('x2', item.get('x_max', None))
                y_max = item.get('y2', item.get('y_max', None))
                if None in (x_min, y_min, x_max, y_max):
                    raise ValueError(f"Box missing coordinates: {item}")
                self.boxes.append({'x_min': float(x_min), 'y_min': float(y_min), 'x_max': float(x_max), 'y_max': float(y_max)})
            else:
                raise TypeError(f"Invalid box format: {item}")

    @staticmethod
    def compute_iou(boxA, boxB):
        """Compute Intersection over Union of two boxes."""
        xA = max(boxA['x_min'], boxB['x_min'])
        yA = max(boxA['y_min'], boxB['y_min'])
        xB = min(boxA['x_max'], boxB['x_max'])
        yB = min(boxA['y_max'], boxB['y_max'])
        interW = max(0.0, xB - xA)
        interH = max(0.0, yB - yA)
        interArea = interW * interH
        areaA = (boxA['x_max'] - boxA['x_min']) * (boxA['y_max'] - boxA['y_min'])
        areaB = (boxB['x_max'] - boxB['x_min']) * (boxB['y_max'] - boxB['y_min'])
        unionArea = areaA + areaB - interArea
        if unionArea <= 0:
            return 0.0
        return interArea / unionArea

    @staticmethod
    def filter_boxes(boxes, iou_thresh=0.8):
        """
        Remove boxes that have IoU >= iou_thresh:
        - If one box completely contains another, remove the larger box.
        - Otherwise, remove the smaller box of the pair.
        Returns a filtered list of boxes.
        """
        rem = set()
        n = len(boxes)
        # Precompute areas
        areas = [ (b['x_max'] - b['x_min']) * (b['y_max'] - b['y_min']) for b in boxes ]
        for i in range(n):
            for j in range(i+1, n):
                if i in rem or j in rem:
                    continue
                iou = TableBBoxCompleter.compute_iou(boxes[i], boxes[j])
                if iou >= iou_thresh:
                    # check containment
                    bi = boxes[i]
                    bj = boxes[j]
                    # i contains j?
                    contains_i_j = (bi['x_min'] <= bj['x_min'] and bi['y_min'] <= bj['y_min'] and
                                     bi['x_max'] >= bj['x_max'] and bi['y_max'] >= bj['y_max'])
                    # j contains i?
                    contains_j_i = (bj['x_min'] <= bi['x_min'] and bj['y_min'] <= bi['y_min'] and
                                     bj['x_max'] >= bi['x_max'] and bj['y_max'] >= bi['y_max'])
                    if contains_i_j:
                        rem.add(i)
                    elif contains_j_i:
                        rem.add(j)
                    else:
                        # remove smaller area
                        if areas[i] < areas[j]:
                            rem.add(i)
                        else:
                            rem.add(j)
        # Build filtered list
        filtered = [boxes[k] for k in range(n) if k not in rem]
        return filtered

    def cluster_coords(self, coords):
        """Cluster 1D coordinates into representative sorted grid lines."""
        if not coords:
            return []
        coords = sorted(coords)
        clusters = []
        current = [coords[0]]
        for v in coords[1:]:
            if abs(v - current[-1]) <= self.tolerance:
                current.append(v)
            else:
                clusters.append(current)
                current = [v]
        clusters.append(current)
        reps = [sum(cluster)/len(cluster) for cluster in clusters]
        return sorted(reps)

    def infer_grid(self):
        """Infer grid lines and full cell boxes, output sorted row-major."""
        # Optionally filter initial boxes by IoU
        self.boxes = TableBBoxCompleter.filter_boxes(self.boxes)
        print("Filtered boxes", len(self.boxes))
        # Collect all x and y boundaries
        xs, ys = [], []
        for b in self.boxes:
            xs.extend([b['x_min'], b['x_max']])
            ys.extend([b['y_min'], b['y_max']])
        x_lines = self.cluster_coords(xs)
        y_lines = self.cluster_coords(ys)
        # Build full grid cells
        grid = []
        for i in range(len(y_lines) - 1):
            for j in range(len(x_lines) - 1):
                cell = {
                    'row': i,
                    'col': j,
                    'x_min': x_lines[j],
                    'y_min': y_lines[i],
                    'x_max': x_lines[j+1],
                    'y_max': y_lines[i+1]
                }
                grid.append(cell)
        grid.sort(key=lambda c: (c['row'], c['col']))
        return {
            'x_lines': x_lines,
            'y_lines': y_lines,
            'cells': grid,
            'n_rows': len(y_lines) - 1,
            'n_cols': len(x_lines) - 1
        }

    @staticmethod
    def iterate_rows(grid_result):
        """Yield rows of cells: each row is a list of cell dicts in left-to-right order."""
        n_rows = grid_result.get('n_rows')
        n_cols = grid_result.get('n_cols')
        cells = grid_result.get('cells', [])
        for i in range(n_rows):
            start = i * n_cols
            end = start + n_cols
            yield cells[start:end]

    @staticmethod
    def iterate_columns(grid_result):
        """Yield columns of cells: each column is a list of cell dicts in top-to-bottom order."""
        n_rows = grid_result.get('n_rows')
        n_cols = grid_result.get('n_cols')
        cells = grid_result.get('cells', [])
        for j in range(n_cols):
            col_cells = []
            for i in range(n_rows):
                col_cells.append(cells[i * n_cols + j])


# Example usage
def getCompleteGrid(bboxes):
    completer = TableBBoxCompleter(bboxes, tolerance=1.0)
    return completer.infer_grid()
    