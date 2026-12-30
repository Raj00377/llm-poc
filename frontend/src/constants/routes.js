// src/constants/routes.js
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/llm-poc-api";

export const API_ROUTES = {
  AUTH_ME: `${API_BASE_URL}/auth/me/`,
  AUTH_LOGIN: `${API_BASE_URL}/auth/login/`,
  AUTH_LOGOUT: `${API_BASE_URL}/auth/logout/`,
  CONVERSATIONS: `${API_BASE_URL}/conversations/`,
  CONVERSATION_DETAIL: (id) => `${API_BASE_URL}/conversations/${id}/`,
  CHAT_DETAIL: (convId) => `${API_BASE_URL}/chat/${convId}/`
};
