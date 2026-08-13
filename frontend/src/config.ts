const withoutTrailingSlash = (value: string) => value.replace(/\/+$/, "");

export const API_BASE_URL = withoutTrailingSlash(
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api",
);

export const IMAGE_BASE_URL = withoutTrailingSlash(
  import.meta.env.VITE_IMAGE_BASE_URL || "http://localhost:8000",
);
