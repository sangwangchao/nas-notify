export interface User {
  id: number
  username: string
  role: 'admin' | 'user'
  is_active: boolean
  created_at: string
}

export interface FieldSpec {
  name: string
  label: string
  type: 'text' | 'password' | 'textarea' | 'number' | 'boolean' | 'select'
  required: boolean
  secret: boolean
  default: any
  placeholder: string
  help_text: string
  options: Array<{ label: string; value: string }>
}

export interface ChannelTypeMeta {
  type: string
  display_name: string
  category: 'domestic' | 'international' | 'generic'
  description: string
  supports_custom_base_url: boolean
  default_base_url: string | null
  fields: FieldSpec[]
}

export interface Channel {
  id: number
  owner_id: number
  name: string
  type: string
  is_public: boolean
  enabled: boolean
  config: Record<string, any>
  proxy_mode: 'inherit' | 'none' | 'custom'
  proxy_url: string | null
  custom_base_url: string | null
  description: string | null
  can_edit: boolean
  created_at: string
  updated_at: string
}

export interface WebhookPreset {
  type: string
  name: string
  description: string
  template: Record<string, any>
  sample_payload: Record<string, any>
}

export interface InboundEndpoint {
  id: number
  owner_id: number
  name: string
  endpoint_key: string
  auth_type: 'none' | 'token_header' | 'token_query' | 'hmac_sha256'
  auth_secret: string | null
  preset_type: string
  parse_template: Record<string, any>
  default_level: string
  default_tags: string[]
  enabled: boolean
  description: string | null
  created_at: string
  updated_at: string
}

export interface RuleTargetGroup {
  primary_channel_id: number
  fallback_channel_ids: number[]
  max_retries: number
}

export interface RoutingRule {
  id: number
  owner_id: number
  name: string
  priority: number
  enabled: boolean
  stop_on_match: boolean
  match_conditions: {
    endpoint_ids?: number[]
    source_types?: string[]
    levels?: string[]
    tags_any?: string[]
    tags_all?: string[]
    keyword_regex?: string
  }
  targets: RuleTargetGroup[]
  description: string | null
  created_at: string
  updated_at: string
}

export interface DeliveryLogItem {
  id: number
  message_id: number
  rule_id: number | null
  channel_id: number | null
  channel_name: string
  channel_type: string
  is_fallback: boolean
  attempt_count: number
  status: 'pending' | 'success' | 'failed'
  request_summary: Record<string, any>
  response_status: number | null
  response_body: string | null
  error_message: string | null
  duration_ms: number
  created_at: string
  finished_at: string | null
}

export interface MessageItem {
  id: number
  owner_id: number
  source_type: string
  endpoint_id: number | null
  title: string
  content: string
  level: string
  format: string
  tags: string[]
  url: string | null
  image_url: string | null
  status: string
  created_at: string
  delivery_count?: number
  raw_payload?: string | null
  deliveries?: DeliveryLogItem[]
}

export interface ApiTokenItem {
  id: number
  name: string
  token_prefix: string
  enabled: boolean
  last_used_at: string | null
  expires_at: string | null
  created_at: string
  token?: string
}

export interface DashboardStats {
  total_messages: number
  today_messages: number
  deliveries_7d: number
  success_rate_7d: number
  active_channels: number
  active_endpoints: number
  active_rules: number
  daily_trend: Array<{ date: string; success: number; failed: number; total: number }>
  recent_failures: MessageItem[]
}
