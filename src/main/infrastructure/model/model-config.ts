/** 模型适配层的默认配置。环境变量可覆盖，便于开发、测试和生产环境切换。 */
export const MODEL_BASE_URL = process.env.DEEPSEEK_BASE_URL ?? 'https://api.deepseek.com'
export const MODEL_NAME = process.env.DEEPSEEK_MODEL ?? 'deepseek-chat'
