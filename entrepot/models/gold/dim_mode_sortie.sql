-- Dimension mode de sortie (FHIR discharge-disposition), avec le cas « séjour en cours ».

select * from (
    values
        ('home',      'Retour à domicile'),
        ('other-hcf', 'Transfert vers un autre établissement'),
        ('exp',       'Décès'),
        ('en-cours',  'Séjour en cours')
) as m (mode_sortie_code, mode_sortie)
