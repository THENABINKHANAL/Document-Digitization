// src/api/vis.ts
import { API_BASE_URL } from '../config';

/**
 * Response from the visualization API.
 */
export interface VisualizationResponse {

  visualizations: string[];
}

/**
 * Send surrounding text and an HTML table to the backend to generate visualizations.
 * @param beforeText Text preceding the table in the document.
 * @param tableText The table HTML string.
 * @param afterText Text following the table in the document.
 * @returns A promise resolving to visualization topics and Plotly HTML figures.
 */
export const fetchVisualizations = async (
  beforeText: string,
  tableText: string,
  afterText: string
): Promise<VisualizationResponse> => {
  const response = await fetch(
    `${API_BASE_URL}/get_vis`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      },
      body: JSON.stringify({ beforeText, tableText, afterText }),
    }
  );

  if (!response.ok) {
    const text = await response.text();
    throw new Error(
      `Visualization API error ${response.status}: ${text}`
    );
  }

  const data = await response.json();

  return data;
};
