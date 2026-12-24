"""
Script gerador dos ícones PNG do PWA e Apple Touch Icon (192x192, 512x512 e 180x180)
salvos em `frontend/public/` usando Pillow.
"""

import os
from PIL import Image, ImageDraw

def create_hub_icon(size: int, output_path: str):
    """Desenha o ícone vetorial estilizado do Hub Financeiro na resolução informada e salva como PNG."""
    # Cria imagem transparente em RGBA
    img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fundo com cantos arredondados (Slate 900)
    corner_radius = int(size * 0.22)
    bg_color = (15, 23, 42, 255) # Slate 900
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=corner_radius, fill=bg_color)

    # Borda sutil de destaque (Slate 800)
    border_color = (30, 41, 59, 255) # Slate 800
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=corner_radius, outline=border_color, width=max(1, size // 64))

    # Glifo central: nós conectados formando linha de tendência ascendente
    # Calcula os pontos-chave proporcionalmente ao tamanho da imagem
    p1 = (int(size * 0.24), int(size * 0.68))
    p2 = (int(size * 0.44), int(size * 0.52))
    p3 = (int(size * 0.60), int(size * 0.60))
    p4 = (int(size * 0.78), int(size * 0.30))

    # Sombra/brilho suave da linha de tendência
    line_width = max(3, int(size * 0.055))
    glow_color = (16, 185, 129, 60)
    draw.line([p1, p2, p3, p4], fill=glow_color, width=line_width + 8, joint="curve")

    # Linha principal da tendência (Emerald 500: #10b981)
    main_line_color = (16, 185, 129, 255)
    draw.line([p1, p2, p3, p4], fill=main_line_color, width=line_width, joint="curve")

    # Ponta de seta apontando para cima no ponto final p4
    arrow_size = int(size * 0.08)
    arrow_pts = [
        p4,
        (p4[0] - arrow_size, p4[1] + int(arrow_size * 0.2)),
        (p4[0] - int(arrow_size * 0.2), p4[1] + arrow_size)
    ]
    draw.polygon(arrow_pts, fill=main_line_color)

    # Nós circulares em cada vértice da linha
    node_radius = max(3, int(size * 0.045))
    for pt in [p1, p2, p3]:
        # Círculo externo
        draw.ellipse([pt[0] - node_radius, pt[1] - node_radius, pt[0] + node_radius, pt[1] + node_radius], fill=(52, 211, 153, 255))
        # Núcleo branco interno
        inner_r = max(1, node_radius // 2)
        draw.ellipse([pt[0] - inner_r, pt[1] - inner_r, pt[0] + inner_r, pt[1] + inner_r], fill=(255, 255, 255, 255))

    # Garante criação do diretório e grava o arquivo PNG final
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    img.save(output_path, "PNG")
    print(f"Generated {output_path} ({size}x{size})")

if __name__ == "__main__":
    public_dir = os.path.abspath("frontend/public")
    create_hub_icon(192, os.path.join(public_dir, "icon-192.png"))
    create_hub_icon(512, os.path.join(public_dir, "icon-512.png"))
    create_hub_icon(180, os.path.join(public_dir, "apple-touch-icon.png"))
