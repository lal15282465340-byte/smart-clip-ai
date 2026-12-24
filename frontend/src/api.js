async function request(path, signal, body) {
  let response
  try {
    response = await fetch(path, {
      method: body ? 'POST' : 'GET',
      body,
      signal: AbortSignal.any([signal, AbortSignal.timeout(body ? 600000 : 15000)]),
      cache: 'no-store',
    })
  } catch (error) {
    if (error.name === 'TimeoutError') throw new Error('请求超时，请检查网络连接。')
    throw new Error('无法连接剪辑服务，请检查网络和后端运行状态。')
  }

  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    if (Array.isArray(detail)) throw new Error(detail.map(item => item.msg).join('，'))
    if (typeof detail === 'string') throw new Error(detail)
    if (response.status === 413) throw new Error('视频大小不能超过 300 MiB。')
    throw new Error('剪辑服务暂时不可用，请检查后端服务。')
  }
  if (!data?.job_id) throw new Error('任务响应异常，未收到任务编号。')
  return data
}

export function submitVideo(file, options, signal) {
  const form = new FormData()
  form.append('file', file)
  for (const [key, value] of Object.entries(options)) form.append(key, String(value))
  return request('/api/videos', signal, form)
}

export function getStatus(id, signal) {
  return request('/api/jobs/' + encodeURIComponent(id), signal)
}

export async function getResults(id, signal) {
  const data = await request('/api/jobs/' + encodeURIComponent(id) + '/results', signal)
  if (!Array.isArray(data.clips)) throw new Error('成品列表格式异常，请重新查询。')
  return data
}
