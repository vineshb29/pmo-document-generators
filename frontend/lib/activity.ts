export type ActivityStatus = "completed" | "processing" | "failed";
export type ToolType = "sow" | "ifa" | "el";

export function recordActivity(filename: string, tool: ToolType, status: ActivityStatus) {
  if (typeof window === "undefined") return;
  
  const key = "company_recent_activity";
  let activities = [];
  try {
    const existing = localStorage.getItem(key);
    if (existing) {
      activities = JSON.parse(existing);
    }
  } catch (e) {}
  
  const newActivity = {
    id: Math.random().toString(36).substring(7),
    filename,
    tool,
    status,
    createdAt: new Date().toISOString()
  };
  
  activities.unshift(newActivity);
  // keep only the last 20 activities
  if (activities.length > 20) {
    activities = activities.slice(0, 20);
  }
  
  localStorage.setItem(key, JSON.stringify(activities));
}
