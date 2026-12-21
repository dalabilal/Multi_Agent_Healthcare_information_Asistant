import "@testing-library/jest-dom";

// jsdom has no object URLs or scrollIntoView
window.URL.createObjectURL = jest.fn(() => "blob:mock");
window.URL.revokeObjectURL = jest.fn();
window.HTMLElement.prototype.scrollIntoView = jest.fn();
