// Vite "?raw" imports (used by tests to read backend source as text).
declare module "*?raw" {
  const content: string;
  export default content;
}
