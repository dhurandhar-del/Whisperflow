import next from "eslint-config-next";

const config = [...next, { ignores: [".next/**", "node_modules/**", "backend/**", "infra/**"] }];

export default config;
