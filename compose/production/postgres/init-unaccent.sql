-- Script para habilitar la extensión unaccent automáticamente
-- Este archivo se ejecuta automáticamente al inicializar PostgreSQL por primera vez

-- Habilitar la extensión unaccent para búsquedas sin tildes
CREATE EXTENSION IF NOT EXISTS unaccent;
