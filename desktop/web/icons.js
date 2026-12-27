"use strict";
const paths = {
  "expand": "M3 9V3h6M15 3h6v6M3 15v6h6M21 15v6h-6",
  "cpu": "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
  "wave": "M2 12h4l3-8 5 16 4-8h4",
  "breakwire": "M2 12h5m10 0h5M10 5L7 1m7 18 3 4M13 5l-3 8h4l-3 6M7 9v6m10-6v6",
  "bulb": "M12 3a6 6 0 0 1 6 6c0 2.5-1.5 4.5-3 6v2H9v-2c-1.5-1.5-3-3.5-3-6a6 6 0 0 1 6-6z M10 19h4 M10 22h4",
  "layers": "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  "folder": "M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  "book": "M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1zm0 0v14",
  "spark": "M12 2l2.4 6.6L21 11l-6.6 2.4L12 20l-2.4-6.6L3 11l6.6-2.4L12 2z",
  "clock": "M12 3a9 9 0 1 0 9 9 9 9 0 0 0-9-9z M12 7v5l3 3",
  "doc": "M6 2h8l6 6v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z M14 2v6h6M8 12h8M8 16h6",
  "play": "M6 4l14 8-14 8V4z",
  "zoomIn": "M10 5v10m-5-5h10M10 2a8 8 0 1 1 0 16 8 8 0 1 1 0-16zM16 16l5 5",
  "zoomOut": "M5 10h10M10 2a8 8 0 1 1 0 16 8 8 0 1 1 0-16zM16 16l5 5",
  "fit": "M4 8V4h4 M20 8V4h-4 M4 16v4h4 M20 16v4h-4",
  "check": "M4 12l5 5L20 7",
  "shield": "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM8.5 11.5l2.5 2.5 5-5",
  "arrow": "M5 12h14 M12 5l7 7-7 7",
  "copy": "M9 9h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V11a2 2 0 0 1 2-2z M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1",
  "exit": "M6 6l12 12M18 6L6 18",
  "help": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18M9.5 9a2.5 2.5 0 1 1 4 2l-1.5 1.5V14M12 17h.1",
  "reset": "M3 10a9 9 0 1 1 2 8M3 4v6h6",
  "lock": "M7 10V7a5 5 0 0 1 10 0v3M5 10h14v11H5zM12 14v3",
  "search": "M10 2a8 8 0 1 1 0 16 8 8 0 1 1 0-16zM16 16l5 5"
};
function icon(name, size=18) {
    return '<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" width="'+size+'" height="'+size+'"><path d="'+paths[name]+'"/></svg>';
}
