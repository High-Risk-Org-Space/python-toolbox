"""Automates image processing by scaling, cropping, and optimizing images.

This script processes images from an input directory by scaling them to a uniform
size, cropping them to a 512x512 square, and converting them to PNG format with
lossless compression. The processed images are saved in an output directory,
preserving the original folder structure.
"""

import os
import logging
from core.patterns import run_batch_operation
from core.media import ImageScaler, ImageCenterCropper, ImageProcessingStrategy

# Set up logging
logging.basicConfig(
    filename='process_log.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Constants for directories
INPUT_DIR = os.path.join(os.getcwd(), "input")
OUTPUT_DIR = os.path.join(os.getcwd(), "output")

def process_images(input_dir, output_dir):
    """
    Recursively processes images using the declarative ImageProcessingStrategy.
    """
    # ⚛️ Catalyst: Declarative "After" state.
    # The complex, imperative logic has been replaced by a simple, declarative
    # call to the batch processing framework. The `ImageProcessingStrategy`
    # encapsulates all the core logic (loading, transforming, saving, optimizing),
    # making this script a clean, readable client of the reusable framework.
    image_pipeline = [
        ImageScaler(size=512),
        ImageCenterCropper(size=512),
    ]

    strategy = ImageProcessingStrategy(
        input_dir=input_dir,
        output_dir=output_dir,
        pipeline=image_pipeline,
        optimize=True
    )

    run_batch_operation(input_dir, strategy, recursive=True)

if __name__ == "__main__":
    # Ensure input directory exists for the script to run standalone
    if not os.path.exists(INPUT_DIR):
        os.makedirs(INPUT_DIR)
        print(f"Created input directory: {INPUT_DIR}. Please add images and run again.")
    else:
        process_images(INPUT_DIR, OUTPUT_DIR)
