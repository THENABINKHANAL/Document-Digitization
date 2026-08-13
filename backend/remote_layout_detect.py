import argparse
import json

import cv2
import layoutparser as lp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("--config", required=True)
    parser.add_argument("--weights", required=True)
    parser.add_argument("--threshold", type=float, default=0.95)
    args = parser.parse_args()

    image = cv2.imread(args.image)
    if image is None:
        raise RuntimeError(f"Cannot read image: {args.image}")

    label_map = {0: "Text", 1: "Title", 2: "List", 3: "Table", 4: "Figure"}
    model = lp.Detectron2LayoutModel(
        args.config,
        model_path=args.weights,
        label_map=label_map,
        extra_config=["MODEL.ROI_HEADS.SCORE_THRESH_TEST", args.threshold],
        device="cuda",
    )
    layout = model.detect(image)
    print(json.dumps([
        {"coordinates": list(block.coordinates), "type": block.type}
        for block in layout
    ]))


if __name__ == "__main__":
    main()
