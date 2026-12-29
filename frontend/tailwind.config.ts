import type { Config } from "tailwindcss";
const config: Config = { content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"], theme: { extend: { colors: { ink: "#17191D", mint: "#19A77A" }, boxShadow: { soft: "0 10px 35px rgba(20,24,30,.06)" } } }, plugins: [] };
export default config;
