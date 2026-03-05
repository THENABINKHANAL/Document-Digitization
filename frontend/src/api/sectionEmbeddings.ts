// src/api/sectionEmbeddings.ts
import { API_BASE_URL } from '../config';

/**
 * Bounding box for a section on the image.
 */
export interface BoundingBox {
  top: number;
  left: number;
  width: number;
  height: number;
}

/**
 * A single match returned by the semantic search + RAG pipeline.
 */
export interface SectionMatch {
  section_id: string;
  image_id: string;
  content: string | null;
  score: number;
  bbox: BoundingBox;
}

/**
 * Combined response from the /get_answer endpoint.
 */
export interface RAGResponse {
  matches: SectionMatch[];
  answer: string;
}

/**
 * Ask the backend for the top-k section matches and the RAG-generated answer.
 * @param question The user’s natural language query.
 * @returns A promise resolving to matches & answer.
 */
export const fetchSectionEmbeddings = async (
  question: string
): Promise<RAGResponse> => {
  const response = await fetch(
    `${API_BASE_URL}/get_answer`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      },
      body: JSON.stringify({ question }),
    }
  );

  if (!response.ok) {
    const text = await response.text();
    throw new Error(
      `Failed to fetch embeddings & answer: ${response.status} ${text}`
    );
  }

  const data = await response.json();

  // Optionally validate shape here
  return {
    matches: (data.matches || []).map((m: any) => ({
      section_id: m.section_id,
      image_id: m.image_id,
      content: m.content ?? null,
      score: m.score,
      bbox: {
        top:    m.bbox.top,
        left:   m.bbox.left,
        width:  m.bbox.width,
        height: m.bbox.height,
      },
    })),
    answer: data.answer,
  };
};
