// The canvas stores normalized top-left boxes. The workcell API always uses original pixels.
export const toEditorBoxes = (boxes, width, height) =>
  boxes.map((box) => ({
    type: 'rect',
    class: box.class_id,
    x: box.x / width,
    y: box.y / height,
    width: box.width / width,
    height: box.height / height
  }))

export const toFieldBoxes = (boxes, width, height) =>
  boxes.map((box) => ({
    class_id: box.class,
    x: box.x * width,
    y: box.y * height,
    width: box.width * width,
    height: box.height * height
  }))
