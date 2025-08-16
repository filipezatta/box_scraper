import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import sys
import logging
import os
from datetime import datetime
import unicodedata
import re

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException
from bs4 import BeautifulSoup
import pandas as pd

# ========================================================================================
# 1. FUNÇÕES AUXILIARES
# ========================================================================================
def remove_accents(input_str):
    if not isinstance(input_str, str): return input_str
    nfkd_form = unicodedata.normalize('NFKD', input_str)
    return u"".join([c for c in nfkd_form if not unicodedata.combining(c)])

def close_any_popups(driver):
    logging.info("Verificando se há popups para fechar...")
    while True:
        try:
            close_button = WebDriverWait(driver, 2).until(EC.element_to_be_clickable((By.XPATH, "//button[normalize-space()='Fechar']")))
            logging.info("Encontrado um popup. Fechando...")
            driver.execute_script("arguments[0].click();", close_button)
            time.sleep(1)
        except TimeoutException:
            logging.info("Nenhum popup adicional encontrado.")
            break

def navigate_to_next_page(driver, current_page, max_page):
    try:
        next_button = None
        if current_page % 10 == 0:
            logging.info(f"Fim do bloco de 10. Clicando na seta '>'...")
            next_arrow_xpath = "//li[contains(@class, 'next') and not(contains(@class, 'disabled'))]/a"
            next_button = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.XPATH, next_arrow_xpath)))
        else:
            next_page_link_xpath = f"//ul[contains(@class, 'pagination')]//a[text()='{current_page + 1}']"
            next_button = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.XPATH, next_page_link_xpath)))
        
        if next_button:
            driver.execute_script("arguments[0].click();", next_button)
            return True
    except TimeoutException:
        logging.error(f"Não foi possível encontrar o botão para a página {current_page + 1}. Encerrando o loop.")
        return False
    return False

# ========================================================================================
# 2. LÓGICA DO SCRAPER
# ========================================================================================
def run_scraper(config, app_instance):
    if config['debug_mode']:
        log_filename = 'box_scraper_log.txt'
        logging.basicConfig(force=True, filename=log_filename, level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', encoding='utf-8')
        logging.info("================ MODO DEBUG ATIVADO ================")
    
    logging.info("🚀 Iniciando automação com Selenium...")
    app_instance.last_result_df = None # Reseta o resultado anterior
    
    # ... (O código de automação do Selenium permanece o mesmo) ...
    try:
        driver = webdriver.Chrome()
        driver.get(config['login_url'])
        driver.maximize_window()
    except WebDriverException as e:
        logging.exception("Erro Crítico ao iniciar o Chrome.")
        messagebox.showerror("Erro Crítico", f"Não foi possível iniciar o Chrome.\n\nErro: {e}")
        return

    if config['username'] and config['password']:
        try:
            logging.info("Tentando login automático...")
            user_field = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "Email")))
            pass_field = driver.find_element(By.ID, "Password")
            login_button = driver.find_element(By.ID, "btnLogar")
            user_field.send_keys(config['username'])
            pass_field.send_keys(config['password'])
            login_button.click()
            logging.info("Credenciais inseridas.")
        except Exception as e:
            logging.exception("Falha no login automático.")
            messagebox.showerror("Erro de Login", f"Não foi possível encontrar os campos de login/senha.\n\nErro: {e}")
            driver.quit()
            return
    else:
        manual_login_prompt = tk.Toplevel(app_instance.root)
        manual_login_prompt.title("Ação Necessária")
        manual_login_prompt.geometry("400x150")
        ttk.Label(manual_login_prompt, text="Por favor, faça o login na janela do Chrome que foi aberta.\n\nEsta janela fechará automaticamente após o login.", wraplength=380, justify=tk.CENTER).pack(pady=20)
        manual_login_prompt.transient(app_instance.root)
        manual_login_prompt.grab_set()
        app_instance.root.update_idletasks()

    try:
        WebDriverWait(driver, 300).until(EC.presence_of_element_located((By.ID, "ribbon")))
        logging.info("✅ Login detectado com sucesso!")
        if not (config['username'] and config['password']):
             manual_login_prompt.destroy()
    except Exception as e:
        logging.exception("Login falhou ou tempo esgotado.")
        if not (config['username'] and config['password']):
            manual_login_prompt.destroy()
        messagebox.showerror("Erro de Login", "Tempo de login esgotado ou login falhou.")
        driver.quit()
        return

    close_any_popups(driver)
    logging.info(f"Navegando para a página de contratos: {config['contracts_url']}")
    driver.get(config['contracts_url'])
    time.sleep(3)
    close_any_popups(driver)

    try:
        logging.info("Procurando e clicando no botão 'Filtrar'...")
        filter_button = WebDriverWait(driver, 20).until(EC.element_to_be_clickable((By.XPATH, "//button[normalize-space()='Filtrar']")))
        driver.execute_script("arguments[0].click();", filter_button)
        logging.info("✅ Botão 'Filtrar' clicado.")
        logging.info("Aguardando os dados da tabela carregarem...")
        WebDriverWait(driver, 30).until(EC.presence_of_element_located((By.XPATH, "//table/tbody/tr")))
        logging.info("✅ Tabela carregada.")
    except Exception as e:
        logging.exception("Falha ao filtrar ou carregar a tabela.")
        messagebox.showerror("Erro na Página", f"Não foi possível clicar em 'Filtrar' ou carregar a tabela.\n\nErro: {e}")
        driver.quit()
        return

    start_page, end_page = 1, 70
    if not config['scrape_all']:
        start_page = config['start_page']
        end_page = config['end_page']
    
    if start_page > 1:
        logging.info(f"Navegando até a página inicial {start_page}...")
        for i in range(1, start_page):
            if not navigate_to_next_page(driver, i, end_page):
                messagebox.showerror("Erro de Paginação", f"Não foi possível navegar até a página inicial {start_page}.")
                driver.quit()
                return
            time.sleep(1)

    all_contracts_data = []
    for page_num in range(start_page, end_page + 1):
        logging.info(f"Lendo página {page_num}...")
        time.sleep(2)
        
        try:
            table_html = driver.find_element(By.TAG_NAME, "table").get_attribute('outerHTML')
            soup = BeautifulSoup(table_html, 'html.parser')
            for row in soup.find('tbody').find_all('tr'):
                cells = [cell.get_text(strip=True) for cell in row.find_all('td')]
                if len(cells) == 9:
                    all_contracts_data.append(cells[:-2])
                elif len(cells) > 0:
                    logging.warning(f"Linha com {len(cells)} colunas foi ignorada.")
        except Exception as e:
            logging.exception(f"Erro ao ler a tabela na página {page_num}.")
            break

        logging.info(f"Página {page_num} lida. Total de contratos até agora: {len(all_contracts_data)}")
        
        if page_num < end_page:
            if not navigate_to_next_page(driver, page_num, end_page):
                break
    
    driver.quit()
    logging.info("Scraping finalizado!")
    
    if all_contracts_data:
        try:
            logging.info("Iniciando pós-processamento dos dados...")
            initial_columns = ["Contrato", "Nome do Aluno", "Idioma", "Vigência Contrato", "Situação Contrato", "Status Rematrícula", "Verificado"]
            df = pd.DataFrame(all_contracts_data, columns=initial_columns)

            df.dropna(how='all', inplace=True) # Remove linhas totalmente em branco

            if config['split_dates']:
                logging.info("Separando colunas de data...")
                df['Vigência Contrato'] = df['Vigência Contrato'].astype(str)
                dates = df['Vigência Contrato'].str.split(' - ', expand=True)
                df['Início Contrato'] = dates[0]
                if dates.shape[1] > 1:
                    df['Fim Contrato'] = dates[1]
                else:
                    df['Fim Contrato'] = ''
                df = df.drop(columns=['Vigência Contrato'])

            string_columns = df.select_dtypes(include=['object']).columns

            if config['remove_accents']:
                logging.info("Removendo acentos...")
                for col in string_columns:
                    df[col] = df[col].apply(remove_accents)

            if config['case_conversion'] == 'upper':
                logging.info("Convertendo texto para MAIÚSCULO...")
                for col in string_columns:
                    df[col] = df[col].str.upper()
            elif config['case_conversion'] == 'lower':
                logging.info("Convertendo texto para minúsculo...")
                for col in string_columns:
                    df[col] = df[col].str.lower()
            
            if config['sort_column'] != "Não ordenar":
                logging.info(f"Ordenando por '{config['sort_column']}' em ordem {config['sort_direction']}...")
                is_ascending = config['sort_direction'] == 'crescente'
                if config['sort_column'] in df.columns:
                    df.sort_values(by=config['sort_column'], ascending=is_ascending, inplace=True)
                else:
                    logging.warning(f"Coluna de ordenação '{config['sort_column']}' não encontrada.")

            logging.info(f"Salvando dados em '{config['output_filename']}' com separador '{config['csv_separator']}'...")
            df.to_csv(config['output_filename'], index=False, encoding='utf-8-sig', sep=config['csv_separator'])
            
            app_instance.last_result_df = df.copy() # Salva o resultado para a prévia

            logging.info(f"🎉 Dados salvos com sucesso!")
            msg = f"Extração e processamento concluídos!\n\n{len(df)} contratos foram salvos em:\n{config['output_filename']}"
            if config['debug_mode']:
                msg += f"\n\nUm log detalhado foi salvo em 'box_scraper_log.txt'."
            messagebox.showinfo("Sucesso!", msg)
            
        except Exception as e:
            logging.exception("Erro durante o pós-processamento dos dados.")
            messagebox.showerror("Erro ao Processar Dados", f"Ocorreu um erro ao tratar os dados salvos.\n\nErro: {e}")
    else:
        logging.warning("Nenhum dado foi extraído.")
        messagebox.showwarning("Aviso", "Nenhum dado foi extraído.")


# ========================================================================================
# 3. INTERFACE GRÁFICA (GUI) com Tkinter
# ========================================================================================
class ScraperApp:
    def __init__(self, root):
        self.root = root
        self.root.title("BOX SCRAPER")
        self.root.resizable(False, False)
        self.style = ttk.Style()
        self.style.theme_use('clam')

        self.last_result_df = None # Armazena o último resultado
        
        # ... (declaração de variáveis tk)
        self.username = tk.StringVar()
        self.password = tk.StringVar()
        self.scrape_choice = tk.StringVar(value="all")
        self.start_page = tk.StringVar(value="1")
        self.end_page = tk.StringVar(value="70")
        self.output_filename = tk.StringVar(value="contratos_extraidos.csv")
        self.login_url = tk.StringVar(value="https://www.cnabox.com.br/")
        self.contracts_url = tk.StringVar(value="https://www.cnabox.com.br/#/Contrato")
        self.debug_mode = tk.BooleanVar(value=False)
        self.split_dates = tk.BooleanVar(value=True)
        self.case_conversion = tk.StringVar(value="original")
        self.remove_accents = tk.BooleanVar(value=True)
        self.sort_column = tk.StringVar(value="Contrato")
        self.sort_direction = tk.StringVar(value="crescente")
        self.csv_separator = tk.StringVar(value=";")

        self.create_widgets()
        self.root.geometry("600x820")

    def create_widgets(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        self.create_info_section(main_frame)
        self.create_config_section(main_frame)
        self.create_processing_section(main_frame)
        self.create_action_section(main_frame)
        self.create_footer_section(main_frame)
        
        self.toggle_page_range()

    def create_info_section(self, parent):
        info_frame = ttk.Frame(parent)
        info_frame.pack(fill=tk.X, expand=True, pady=(0, 5))
        desc_frame = ttk.LabelFrame(info_frame, text="DESCRIÇÃO", padding="10")
        desc_frame.pack(fill=tk.X, pady=5)
        ttk.Label(desc_frame, text="Este programa automatiza a extração e tratamento de dados da tabela de contratos do site CNA Box.", wraplength=550).pack(anchor="w")
        usage_frame = ttk.LabelFrame(info_frame, text="COMO USAR", padding="10")
        usage_frame.pack(fill=tk.X, pady=5)
        ttk.Label(usage_frame, text="1. (Opcional) Insira seu login e senha para login automático.\n"
                                     "2. Se não inserir, uma janela do Chrome abrirá para login manual.\n"
                                     "3. Configure as opções de extração e tratamento.\n"
                                     "4. Clique em 'Iniciar Scraper' e aguarde a conclusão.", wraplength=550, justify=tk.LEFT).pack(anchor="w")

    def create_config_section(self, parent):
        # ... (código da seção de configuração sem alteração)
        config_frame = ttk.LabelFrame(parent, text="CONFIGURAÇÕES DE EXTRAÇÃO", padding="10")
        config_frame.pack(fill=tk.X, pady=5, expand=True)
        config_frame.grid_columnconfigure(1, weight=1)
        ttk.Label(config_frame, text="Login (opcional):").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(config_frame, textvariable=self.username, width=40).grid(row=0, column=1, sticky="ew")
        ttk.Label(config_frame, text="Senha (opcional):").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(config_frame, textvariable=self.password, show="*", width=40).grid(row=1, column=1, sticky="ew")
        ttk.Separator(config_frame).grid(row=2, columnspan=2, sticky='ew', pady=5)
        ttk.Radiobutton(config_frame, text="Extrair todas as páginas", variable=self.scrape_choice, value="all", command=self.toggle_page_range).grid(row=3, column=0, columnspan=2, sticky='w')
        ttk.Radiobutton(config_frame, text="Extrair intervalo específico:", variable=self.scrape_choice, value="range", command=self.toggle_page_range).grid(row=4, column=0, sticky='w')
        self.range_frame = ttk.Frame(config_frame)
        self.range_frame.grid(row=4, column=1, sticky='w')
        ttk.Label(self.range_frame, text="De:").pack(side=tk.LEFT)
        self.start_entry = ttk.Entry(self.range_frame, textvariable=self.start_page, width=5)
        self.start_entry.pack(side=tk.LEFT, padx=5)
        ttk.Label(self.range_frame, text="Até:").pack(side=tk.LEFT)
        self.end_entry = ttk.Entry(self.range_frame, textvariable=self.end_page, width=5)
        self.end_entry.pack(side=tk.LEFT, padx=5)
        ttk.Separator(config_frame).grid(row=5, columnspan=2, sticky='ew', pady=5)
        ttk.Label(config_frame, text="Nome do arquivo:").grid(row=6, column=0, sticky="w", pady=2)
        ttk.Entry(config_frame, textvariable=self.output_filename).grid(row=6, column=1, sticky="ew")
        ttk.Label(config_frame, text="URL do Box:").grid(row=7, column=0, sticky="w", pady=2)
        ttk.Entry(config_frame, textvariable=self.login_url).grid(row=7, column=1, sticky="ew")
        ttk.Label(config_frame, text="URL dos Contratos:").grid(row=8, column=0, sticky="w", pady=2)
        ttk.Entry(config_frame, textvariable=self.contracts_url).grid(row=8, column=1, sticky="ew")
        
    def create_processing_section(self, parent):
        # ... (código da seção de tratamento sem alteração)
        proc_frame = ttk.LabelFrame(parent, text="TRATAMENTO DOS DADOS", padding="10")
        proc_frame.pack(fill=tk.X, pady=5, expand=True)
        proc_frame.grid_columnconfigure(1, weight=1)
        ttk.Checkbutton(proc_frame, text="Separar início e fim de contrato", variable=self.split_dates).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(proc_frame, text="Remover acentos", variable=self.remove_accents).grid(row=1, column=0, columnspan=2, sticky="w")
        case_frame = ttk.Frame(proc_frame)
        case_frame.grid(row=2, column=0, columnspan=2, sticky="w", pady=5)
        ttk.Label(case_frame, text="Formato do texto:").pack(side=tk.LEFT, anchor="w")
        ttk.Radiobutton(case_frame, text="Original", variable=self.case_conversion, value="original").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(case_frame, text="MAIÚSCULO", variable=self.case_conversion, value="upper").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(case_frame, text="minúsculo", variable=self.case_conversion, value="lower").pack(side=tk.LEFT, padx=5)
        sort_frame = ttk.Frame(proc_frame)
        sort_frame.grid(row=3, column=0, columnspan=2, sticky="w", pady=5)
        ttk.Label(sort_frame, text="Ordenar por:").pack(side=tk.LEFT, anchor="w")
        sort_columns = ["Não ordenar", "Contrato", "Nome do Aluno", "Idioma", "Situação Contrato", "Status Rematrícula", "Verificado", "Início Contrato", "Fim Contrato"]
        self.sort_combo = ttk.Combobox(sort_frame, textvariable=self.sort_column, values=sort_columns, state="readonly", width=18)
        self.sort_combo.pack(side=tk.LEFT, padx=5)
        self.sort_combo.set("Contrato")
        ttk.Radiobutton(sort_frame, text="Crescente", variable=self.sort_direction, value="crescente").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(sort_frame, text="Decrescente", variable=self.sort_direction, value="decrescente").pack(side=tk.LEFT, padx=5)
        sep_frame = ttk.Frame(proc_frame)
        sep_frame.grid(row=4, column=0, columnspan=2, sticky="w", pady=5)
        ttk.Label(sep_frame, text="Separador do CSV:").pack(side=tk.LEFT, anchor="w")
        ttk.Entry(sep_frame, textvariable=self.csv_separator, width=5).pack(side=tk.LEFT, padx=5)

    def create_action_section(self, parent):
        action_frame = ttk.Frame(parent, padding="10 0 0 0")
        action_frame.pack(fill=tk.X, expand=True)

        self.start_button = ttk.Button(action_frame, text="Iniciar Scraper", command=self.start_scraping_thread, style="Accent.TButton")
        self.start_button.pack(side=tk.RIGHT)
        
        self.view_result_button = ttk.Button(action_frame, text="Ver Resultado", command=self.show_result_preview, state="disabled")
        self.view_result_button.pack(side=tk.RIGHT, padx=5)

        self.view_log_button = ttk.Button(action_frame, text="Ver Log", command=self.open_log_file, state="disabled")
        self.view_log_button.pack(side=tk.RIGHT, padx=5)

        self.debug_check = ttk.Checkbutton(action_frame, text="Modo Debug (salvar log)", variable=self.debug_mode)
        self.debug_check.pack(side=tk.LEFT)
        self.style.configure("Accent.TButton", foreground="white", background="#0078D7")

    def create_footer_section(self, parent):
        # ... (código do rodapé sem alteração)
        footer_frame = ttk.Frame(parent)
        footer_frame.pack(fill=tk.X, side=tk.BOTTOM, pady="10 0")
        update_date = datetime.now().strftime("%d/%m/%Y")
        footer_label = ttk.Label(footer_frame, text=f"Versão 1.0  |  Última atualização: {update_date}  |  Feito por Filipe Zatta", foreground="gray")
        footer_label.pack()

    def toggle_page_range(self):
        state = "disabled" if self.scrape_choice.get() == "all" else "normal"
        self.start_entry.config(state=state)
        self.end_entry.config(state=state)

    def start_scraping_thread(self):
        self.view_result_button.config(state="disabled") # Desabilita os botões ao iniciar
        self.view_log_button.config(state="disabled")
        
        # ... (código para pegar config e iniciar thread)
        try:
            config = {
                "username": self.username.get(), "password": self.password.get(),
                "scrape_all": self.scrape_choice.get() == "all",
                "start_page": int(self.start_page.get()), "end_page": int(self.end_page.get()),
                "output_filename": self.output_filename.get(),
                "login_url": self.login_url.get(), "contracts_url": self.contracts_url.get(),
                "debug_mode": self.debug_mode.get(),
                "split_dates": self.split_dates.get(), "case_conversion": self.case_conversion.get(),
                "remove_accents": self.remove_accents.get(), "sort_column": self.sort_column.get(),
                "sort_direction": self.sort_direction.get(), "csv_separator": self.csv_separator.get()
            }
            if not config['output_filename'].lower().endswith('.csv'):
                messagebox.showerror("Erro de Configuração", "O nome do arquivo de saída deve terminar com .csv")
                return
        except ValueError:
            messagebox.showerror("Erro de Configuração", "Os números das páginas devem ser valores inteiros.")
            return

        self.start_button.config(state="disabled", text="Executando...")
        scraper_thread = threading.Thread(target=self.run_and_handle_gui, args=(config, self))
        scraper_thread.start()


    def run_and_handle_gui(self, config, app_instance):
        try:
            run_scraper(config, app_instance)
        except Exception as e:
            logging.exception("Ocorreu um erro fatal inesperado na thread do scraper.")
            messagebox.showerror("Erro Fatal", f"Ocorreu um erro inesperado e grave:\n\n{e}")
        finally:
            self.start_button.config(state="normal", text="Iniciar Scraper")
            if self.last_result_df is not None and not self.last_result_df.empty:
                self.view_result_button.config(state="normal")
            if config['debug_mode'] and os.path.exists('box_scraper_log.txt'):
                self.view_log_button.config(state="normal")

    def show_result_preview(self):
        if self.last_result_df is None or self.last_result_df.empty:
            messagebox.showinfo("Sem Resultado", "Nenhum resultado para exibir. Execute o scraper primeiro.")
            return

        preview_window = tk.Toplevel(self.root)
        preview_window.title("Prévia do Resultado")
        preview_window.geometry("800x500")

        frame = ttk.Frame(preview_window, padding="10")
        frame.pack(expand=True, fill="both")
        
        tree = ttk.Treeview(frame, show="headings")
        
        df = self.last_result_df
        tree["columns"] = list(df.columns)

        for col in df.columns:
            tree.heading(col, text=col)
            tree.column(col, width=100, anchor="w")
        
        # Primeiras 10 linhas
        for index, row in df.head(10).iterrows():
            tree.insert("", "end", values=list(row))
        
        # Separador se houver mais de 20 linhas
        if len(df) > 20:
            tree.insert("", "end", values=["..."] * len(df.columns))

        # Últimas 10 linhas
        for index, row in df.tail(10).iterrows():
            tree.insert("", "end", values=list(row))

        # Scrollbars
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        vsb.pack(side='right', fill='y')
        tree.configure(yscrollcommand=vsb.set)
        hsb = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        hsb.pack(side='bottom', fill='x')
        tree.configure(xscrollcommand=hsb.set)

        tree.pack(expand=True, fill="both")

    def open_log_file(self):
        log_filename = 'box_scraper_log.txt'
        if os.path.exists(log_filename):
            try:
                os.startfile(log_filename) # Específico do Windows, como solicitado pelo ambiente do usuário
            except Exception as e:
                messagebox.showerror("Erro", f"Não foi possível abrir o arquivo de log.\n\n{e}")
        else:
            messagebox.showinfo("Arquivo não Encontrado", "O arquivo de log não foi encontrado. Execute o scraper com o Modo Debug ativado para criá-lo.")


# ========================================================================================
# 4. PONTO DE ENTRADA DA APLICAÇÃO
# ========================================================================================
if __name__ == "__main__":
    root = tk.Tk()
    app = ScraperApp(root)
    root.mainloop()