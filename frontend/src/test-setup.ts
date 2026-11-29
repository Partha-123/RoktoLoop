import "@testing-library/jest-dom/vitest";

// jsdom does not implement <dialog>.showModal/close; give it the minimal behaviour the app relies on.
if (typeof HTMLDialogElement !== "undefined" && !HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) { this.open = false; this.dispatchEvent(new Event("close")); };
}
window.scrollTo = () => {}; // not implemented in jsdom
