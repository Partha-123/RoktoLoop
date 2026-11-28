import { rememberLang, savedLang } from "../i18n";

describe("language preference", () => {
  beforeEach(() => localStorage.clear());

  it("defaults to Bangla", () => {
    expect(savedLang()).toBe("bn");
  });

  it("remembers the chosen language and sets <html lang>", () => {
    rememberLang("en");
    expect(savedLang()).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    rememberLang("bn");
    expect(savedLang()).toBe("bn");
  });

  it("ignores junk values", () => {
    localStorage.setItem("rl_lang", "fr");
    expect(savedLang()).toBe("bn");
  });
});
